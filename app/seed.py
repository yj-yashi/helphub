"""Demo sample data so an empty deployment is not a blank page.
Everything here is fictional and labelled [Demo]; locations are real city coordinates.
Demo accounts use a reserved .invalid email domain and are excluded from /api/stats."""
import secrets
from .security import hash_pw

DEMO_DOMAIN = "demo.helphub.invalid"

NGOS = ["Demo NGO – Jaipur Relief", "Demo NGO – Delhi Care", "Demo NGO – Mumbai Aid"]
# (ngo index, title, description, category, city lat, lng, goal, already pledged)
NEEDS = [
 (0, "Dry rations for flood-hit families", "Rice, dal and oil packs for 50 families.", "food", 26.9124, 75.7873, 50, 18),
 (0, "School bags for government school", "Bags and notebooks for 40 students.", "education", 26.9124, 75.7873, 40, 5),
 (0, "Winter blankets", "Blankets for a night shelter.", "clothing", 26.4499, 74.6399, 60, 22),
 (1, "Medicines for a free clinic", "Basic first-aid and fever medicines.", "medical", 28.6139, 77.2090, 30, 12),
 (1, "Warm clothes drive", "Jackets and sweaters for street families.", "clothing", 28.7041, 77.1025, 80, 0),
 (1, "Cooked meals for night shelter", "Daily meals for 25 people for a week.", "food", 28.5355, 77.3910, 25, 25),
 (2, "Wheelchairs for elderly care home", "Two wheelchairs and walking aids.", "medical", 19.0760, 72.8777, 6, 2),
 (2, "Tarpaulin sheets after heavy rain", "Temporary shelter for 20 households.", "shelter", 19.2183, 72.9781, 20, 7),
 (2, "Study kits for evening classes", "Stationery for 35 children.", "education", 18.5204, 73.8567, 35, 10),
]

def seed(c):
    if c.execute("SELECT 1 FROM needs LIMIT 1").fetchone():
        return False
    ids = []
    for i, name in enumerate(NGOS):
        cur = c.execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'ngo')",
                        (name, f"ngo{i}@{DEMO_DOMAIN}", hash_pw(secrets.token_urlsafe(16))))
        ids.append(cur.lastrowid)
    donor = c.execute("INSERT INTO users(name,email,pw,role) VALUES('Demo donor',?,?,'donor')",
                      (f"donor@{DEMO_DOMAIN}", hash_pw(secrets.token_urlsafe(16)))).lastrowid
    for ngo, title, desc, cat, lat, lng, goal, done in NEEDS:
        nid = c.execute("INSERT INTO needs(ngo_id,title,description,category,lat,lng,goal,status) VALUES(?,?,?,?,?,?,?,?)",
                        (ids[ngo], "[Demo] " + title, desc + " (sample data)", cat, lat, lng, goal,
                         "fulfilled" if done >= goal else "open")).lastrowid
        if done:
            c.execute("INSERT INTO pledges(need_id,donor_id,qty) VALUES(?,?,?)", (nid, donor, done))
    c.commit()
    return True
