import os, tempfile, threading
import pytest
from fastapi.testclient import TestClient

@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("HELPHUB_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("HELPHUB_SEED", "0")
    from app import db, main
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    main._hits.clear()
    with TestClient(main.app) as c:
        yield c

def reg(c, role, email, name="Test User"):
    r = c.post("/api/register", json={"name": name, "email": email, "password": "password123", "role": role})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}

NEED = {"title": "Rice for 50 families", "category": "food", "lat": 26.9, "lng": 75.8, "goal": 10}

def test_register_login_and_duplicate(client):
    reg(client, "ngo", "a@x.org")
    assert client.post("/api/register", json={"name": "Dup", "email": "A@x.org", "password": "password123", "role": "ngo"}).status_code == 409
    assert client.post("/api/login", json={"email": "a@x.org", "password": "wrongwrong"}).status_code == 401
    assert client.post("/api/login", json={"email": "a@x.org", "password": "password123"}).status_code == 200

def test_validation(client):
    assert client.post("/api/register", json={"name": "A", "email": "bad", "password": "short", "role": "ngo"}).status_code == 422
    h = reg(client, "ngo", "n@x.org")
    assert client.post("/api/needs", json={**NEED, "goal": 0}, headers=h).status_code == 422
    assert client.post("/api/needs", json={**NEED, "lat": 120}, headers=h).status_code == 422

def test_roles_enforced(client):
    ngo, donor = reg(client, "ngo", "n@x.org"), reg(client, "donor", "d@x.org")
    assert client.post("/api/needs", json=NEED).status_code == 401
    assert client.post("/api/needs", json=NEED, headers=donor).status_code == 403
    nid = client.post("/api/needs", json=NEED, headers=ngo).json()["id"]
    assert client.post(f"/api/needs/{nid}/pledge", json={"qty": 1}, headers=ngo).status_code == 403

def test_pledge_progress_and_fulfil(client):
    ngo, donor = reg(client, "ngo", "n@x.org"), reg(client, "donor", "d@x.org")
    nid = client.post("/api/needs", json=NEED, headers=ngo).json()["id"]
    assert client.post(f"/api/needs/{nid}/pledge", json={"qty": 4}, headers=donor).json()["pledged"] == 4
    assert client.post(f"/api/needs/{nid}/pledge", json={"qty": 7}, headers=donor).status_code == 422
    d = client.post(f"/api/needs/{nid}/pledge", json={"qty": 6}, headers=donor).json()
    assert d["status"] == "fulfilled"
    assert client.post(f"/api/needs/{nid}/pledge", json={"qty": 1}, headers=donor).status_code == 409
    assert client.get("/api/needs").json() == []

def test_concurrent_pledges_never_overpledge(client, monkeypatch):
    monkeypatch.setattr('app.main.AUTH_LIMIT', 1000)
    ngo = reg(client, "ngo", "n@x.org")
    donors = [reg(client, "donor", f"d{i}@x.org") for i in range(25)]
    nid = client.post("/api/needs", json={**NEED, "goal": 10}, headers=ngo).json()["id"]
    codes = []
    def go(h):
        codes.append(client.post(f"/api/needs/{nid}/pledge", json={"qty": 1}, headers=h).status_code)
    ts = [threading.Thread(target=go, args=(h,)) for h in donors]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert codes.count(201) == 10
    assert client.get(f"/api/needs/{nid}").json()["pledged"] == 10

def test_nearest_first_and_category_filter(client):
    ngo = reg(client, "ngo", "n@x.org")
    near = client.post("/api/needs", json={**NEED, "title": "Near Jaipur"}, headers=ngo).json()
    far = client.post("/api/needs", json={**NEED, "title": "Far Delhi", "lat": 28.6, "lng": 77.2, "category": "medical"}, headers=ngo).json()
    r = client.get("/api/needs", params={"lat": 26.91, "lng": 75.79}).json()
    assert [n["id"] for n in r] == [near["id"], far["id"]]
    assert r[0]["distance_km"] < 5 < r[1]["distance_km"]
    assert [n["id"] for n in client.get("/api/needs", params={"category": "medical"}).json()] == [far["id"]]

def test_messages_rules(client):
    ngo, other, donor = reg(client, "ngo", "n@x.org"), reg(client, "ngo", "o@x.org"), reg(client, "donor", "d@x.org")
    nid = client.post("/api/needs", json=NEED, headers=ngo).json()["id"]
    assert client.post(f"/api/needs/{nid}/messages", json={"body": "Can I deliver Monday?"}, headers=donor).status_code == 201
    assert client.post(f"/api/needs/{nid}/messages", json={"body": "hi"}, headers=other).status_code == 403
    assert client.post(f"/api/needs/{nid}/messages", json={"body": "Yes"}, headers=ngo).status_code == 201
    assert [m["role"] for m in client.get(f"/api/needs/{nid}/messages").json()] == ["donor", "ngo"]

def test_html_is_stored_raw_ui_escapes(client):
    ngo = reg(client, "ngo", "n@x.org")
    r = client.post("/api/needs", json={**NEED, "title": "<script>x</script>"}, headers=ngo)
    assert r.status_code == 201  # escaping happens in the UI (checked below)
    assert "esc(" in open(os.path.join(os.path.dirname(__file__), "..", "static", "index.html")).read()

def test_rate_limit(client):
    codes = [client.post("/api/login", json={"email": "a@x.org", "password": "x"}).status_code for _ in range(23)]
    assert codes[:20] == [401] * 20 and codes[20:] == [429] * 3

def test_stats_and_health(client):
    reg(client, "ngo", "n@x.org"); reg(client, "donor", "d@x.org")
    assert client.get("/api/stats").json()["ngos"] == 1
    assert client.get("/healthz").json() == {"ok": True}

def test_haversine():
    from app.geo import km
    assert abs(km(26.9124, 75.7873, 28.6139, 77.2090) - 237) < 6  # Jaipur-Delhi

def test_seed_demo_data_labelled_and_not_counted(monkeypatch, tmp_path):
    monkeypatch.setenv("HELPHUB_SEED", "1")
    from app import db, main
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "s.db"))
    with TestClient(main.app) as c:
        needs = c.get("/api/needs").json()
        assert needs and all(n["title"].startswith("[Demo]") for n in needs)
        st = c.get("/api/stats").json()
        assert st["ngos"] == 0 and st["donors"] == 0 and st["needs"] == 9
    with TestClient(main.app) as c:   # restart must not duplicate
        assert c.get("/api/stats").json()["needs"] == 9
