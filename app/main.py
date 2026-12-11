import asyncio, json, os, sqlite3, time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .geo import km
from .security import check_pw, hash_pw, new_token

AUTH_LIMIT = int(os.environ.get("HELPHUB_AUTH_LIMIT", "20"))  # register/login per IP per minute
CATEGORIES = ["food", "medical", "clothing", "shelter", "education", "other"]
STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app):
    db.init()
    if os.environ.get("HELPHUB_SEED", "1") != "0":
        from .seed import seed
        with db.connect() as c:
            seed(c)
    yield

app = FastAPI(title="HelpHub", lifespan=lifespan)

# ---------- live updates (server-sent events) ----------
subscribers: set = set()

def publish(kind: str, data: dict):
    msg = json.dumps({"type": kind, **data})
    for q in list(subscribers):
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:
            subscribers.discard(q)

@app.get("/api/stream")
async def stream(request: Request):
    q: asyncio.Queue = asyncio.Queue(maxsize=200)
    subscribers.add(q)

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    m = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {m}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            subscribers.discard(q)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ---------- auth ----------
_hits = defaultdict(deque)

def rate_limit(request: Request, limit=60, window=60):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    q = _hits[ip]; now = time.time()
    while q and q[0] < now - window: q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Too many requests, slow down")
    q.append(now)

def auth_limit(request: Request):
    rate_limit(request, AUTH_LIMIT)

def conn():
    c = db.connect()
    try:
        yield c
    finally:
        c.close()

def current_user(authorization: Optional[str] = Header(None), c=Depends(conn)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Login required")
    row = c.execute("SELECT u.* FROM tokens t JOIN users u ON u.id=t.user_id WHERE t.token=?",
                    (authorization[7:].strip(),)).fetchone()
    if not row:
        raise HTTPException(401, "Invalid token")
    return row

class Register(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["ngo", "donor"]

class Login(BaseModel):
    email: str
    password: str

@app.post("/api/register", dependencies=[Depends(auth_limit)])
def register(body: Register, c=Depends(conn)):
    try:
        cur = c.execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,?)",
                        (body.name.strip(), body.email.lower(), hash_pw(body.password), body.role))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email already registered")
    tok = new_token()
    c.execute("INSERT INTO tokens(token,user_id) VALUES(?,?)", (tok, cur.lastrowid)); c.commit()
    publish("user", {"role": body.role})
    return {"token": tok, "name": body.name.strip(), "role": body.role}

@app.post("/api/login", dependencies=[Depends(auth_limit)])
def login(body: Login, c=Depends(conn)):
    u = c.execute("SELECT * FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    if not u or not check_pw(body.password, u["pw"]):
        raise HTTPException(401, "Wrong email or password")
    tok = new_token()
    c.execute("INSERT INTO tokens(token,user_id) VALUES(?,?)", (tok, u["id"])); c.commit()
    return {"token": tok, "name": u["name"], "role": u["role"]}

# ---------- needs ----------
class NeedIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=1000)
    category: Literal["food", "medical", "clothing", "shelter", "education", "other"]
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    goal: int = Field(gt=0, le=100000)

def need_dict(r, pledged, dist=None):
    d = {"id": r["id"], "ngo": r["ngo_name"], "title": r["title"], "description": r["description"],
         "category": r["category"], "lat": r["lat"], "lng": r["lng"], "goal": r["goal"],
         "pledged": pledged, "status": r["status"], "created": r["created"]}
    if dist is not None: d["distance_km"] = round(dist, 1)
    return d

NEED_SQL = """SELECT n.*, u.name AS ngo_name, COALESCE((SELECT SUM(qty) FROM pledges p WHERE p.need_id=n.id),0) AS pledged
              FROM needs n JOIN users u ON u.id=n.ngo_id"""

@app.post("/api/needs", status_code=201)
def create_need(body: NeedIn, user=Depends(current_user), c=Depends(conn)):
    if user["role"] != "ngo":
        raise HTTPException(403, "Only NGOs can post needs")
    cur = c.execute("INSERT INTO needs(ngo_id,title,description,category,lat,lng,goal) VALUES(?,?,?,?,?,?,?)",
                    (user["id"], body.title.strip(), body.description.strip(), body.category, body.lat, body.lng, body.goal))
    c.commit()
    r = c.execute(NEED_SQL + " WHERE n.id=?", (cur.lastrowid,)).fetchone()
    d = need_dict(r, r["pledged"]); publish("need", d)
    return d

@app.get("/api/needs")
def list_needs(category: Optional[str] = None, lat: Optional[float] = Query(None, ge=-90, le=90),
               lng: Optional[float] = Query(None, ge=-180, le=180), status: str = "open", c=Depends(conn)):
    sql, args = NEED_SQL + " WHERE n.status=?", [status]
    if category:
        sql += " AND n.category=?"; args.append(category)
    rows = c.execute(sql, args).fetchall()
    out = [need_dict(r, r["pledged"], km(lat, lng, r["lat"], r["lng"]) if lat is not None and lng is not None else None) for r in rows]
    out.sort(key=lambda d: d.get("distance_km", -d["created"]))
    return out

@app.get("/api/needs/{nid}")
def get_need(nid: int, c=Depends(conn)):
    r = c.execute(NEED_SQL + " WHERE n.id=?", (nid,)).fetchone()
    if not r: raise HTTPException(404, "Need not found")
    return need_dict(r, r["pledged"])

class PledgeIn(BaseModel):
    qty: int = Field(gt=0, le=100000)

@app.post("/api/needs/{nid}/pledge", status_code=201)
def pledge(nid: int, body: PledgeIn, user=Depends(current_user), c=Depends(conn)):
    if user["role"] != "donor":
        raise HTTPException(403, "Only donors can pledge")
    # atomic: check remaining and insert in one write transaction (no overpledge under concurrency)
    c.execute("BEGIN IMMEDIATE")
    try:
        r = c.execute(NEED_SQL + " WHERE n.id=?", (nid,)).fetchone()
        if not r:
            raise HTTPException(404, "Need not found")
        if r["status"] != "open":
            raise HTTPException(409, "This need is already fulfilled")
        remaining = r["goal"] - r["pledged"]
        if body.qty > remaining:
            raise HTTPException(422, f"Only {remaining} still needed")
        c.execute("INSERT INTO pledges(need_id,donor_id,qty) VALUES(?,?,?)", (nid, user["id"], body.qty))
        if body.qty == remaining:
            c.execute("UPDATE needs SET status='fulfilled' WHERE id=?", (nid,))
        c.commit()
    except Exception:
        c.rollback(); raise
    r = c.execute(NEED_SQL + " WHERE n.id=?", (nid,)).fetchone()
    d = need_dict(r, r["pledged"]); publish("pledge", d)
    return d

# ---------- messages (per need) ----------
class MsgIn(BaseModel):
    body: str = Field(min_length=1, max_length=500)

@app.get("/api/needs/{nid}/messages")
def messages(nid: int, c=Depends(conn)):
    rows = c.execute("""SELECT m.id, m.body, m.created, u.name, u.role FROM messages m
                        JOIN users u ON u.id=m.user_id WHERE m.need_id=? ORDER BY m.id""", (nid,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/needs/{nid}/messages", status_code=201)
def post_message(nid: int, body: MsgIn, user=Depends(current_user), c=Depends(conn)):
    n = c.execute("SELECT ngo_id FROM needs WHERE id=?", (nid,)).fetchone()
    if not n: raise HTTPException(404, "Need not found")
    if user["role"] == "ngo" and n["ngo_id"] != user["id"]:
        raise HTTPException(403, "Only the owning NGO can reply here")
    cur = c.execute("INSERT INTO messages(need_id,user_id,body) VALUES(?,?,?)", (nid, user["id"], body.body.strip()))
    c.commit()
    m = {"id": cur.lastrowid, "need_id": nid, "body": body.body.strip(), "name": user["name"], "role": user["role"]}
    publish("message", m)
    return m

@app.get("/api/stats")
def stats(c=Depends(conn)):
    g = lambda q: c.execute(q).fetchone()[0]
    real = "email NOT LIKE '%@demo.helphub.invalid'"   # demo accounts are not counted as users
    return {"ngos": g(f"SELECT COUNT(*) FROM users WHERE role='ngo' AND {real}"),
            "donors": g(f"SELECT COUNT(*) FROM users WHERE role='donor' AND {real}"),
            "needs": g("SELECT COUNT(*) FROM needs"), "fulfilled": g("SELECT COUNT(*) FROM needs WHERE status='fulfilled'"),
            "units_pledged": g("SELECT COALESCE(SUM(qty),0) FROM pledges")}

@app.get("/healthz")
def health(): return {"ok": True}

@app.get("/")
def index(): return FileResponse(STATIC / "index.html")

app.mount("/static", StaticFiles(directory=STATIC), name="static")
