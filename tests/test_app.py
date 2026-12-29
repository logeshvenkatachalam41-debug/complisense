"""End-to-end tests on a temporary database.  Run:  python -m unittest discover tests"""
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["COMPLISENSE_DB"] = str(Path(TMP) / "test.db")
sys.path.insert(0, str(Path(__file__).parent.parent))

import accounts  # noqa: E402
import database as db  # noqa: E402
from app import app  # noqa: E402

PASSWORD = "test-pass-1"


def post(client, url, data, page=None):
    html = client.get(page or url).get_data(as_text=True)
    token = re.search(r'name="csrf" value="(\w+)"', html).group(1)
    return client.post(url, data={**data, "csrf": token}, follow_redirects=True)


def login(url, username):
    client = app.test_client()
    return client, post(client, url, {"username": username, "password": PASSWORD})


def student(register, department):
    client = app.test_client()
    post(client, "/register", {"name": "Test Student", "register_number": register,
         "email": register + "@example.com", "department": department, "year": "3",
         "password": PASSWORD, "confirm": PASSWORD})
    post(client, "/login", {"username": register, "password": PASSWORD})
    return client


def tracking(response):
    return re.search(r"(CS|AN)-\d{4}-[0-9A-F]+", response.text).group(0)


class FlowTest(unittest.TestCase):
    def test_roles_and_anonymous(self):
        accounts.create_principal("head", PASSWORD)
        with self.assertRaises(ValueError):
            accounts.create_principal("second", PASSWORD)
        head, r = login("/principal/login", "head")
        self.assertIn("All departments", r.text)
        for name, department in (("aiml", "AI & ML"), ("cs", "Computer Science")):
            post(head, "/principal/staff", {"username": name, "password": PASSWORD,
                                            "department": department})

        post(app.test_client(), "/anonymous", {"department": "English",
             "complaint": "The library closes too early before exams"})
        r = post(app.test_client(), "/anonymous", {"department": "English",
             "complaint": "The library closes too early before exams"})
        self.assertIn("similar complaint(s)", r.text)

        ai = student("AIREG1", "AI & ML")
        named = tracking(post(ai, "/submit", {"complaint": "The college bus is late every morning"}))
        # anonymous, submitted while a student is logged in: still no link to the student
        r = post(ai, "/anonymous", {"department": "AI & ML",
                                    "complaint": "Seniors are ragging first year students"})
        anon = tracking(r)
        self.assertTrue(anon.startswith("AN-"))
        row = db.query("SELECT * FROM complaints WHERE tracking_id = ?", (anon,))[0]
        self.assertIsNone(row["student_id"])
        self.assertNotIn("Seniors are ragging", ai.get("/my-complaints").text)
        other = tracking(post(app.test_client(), "/anonymous", {
            "department": "Computer Science", "complaint": "The classroom projector is not working"}))

        aiml, _ = login("/staff/login", "aiml")
        page = aiml.get("/staff/complaints").text
        self.assertIn(named, page)
        self.assertIn(anon, page)
        self.assertNotIn(other, page)
        self.assertEqual((page.count("AIREG1"), page.count("Test Student")), (1, 1))  # named one only
        self.assertNotIn(other, aiml.get("/staff/insights").text)
        for url in ("/principal/insights", "/principal/complaints", "/principal/staff",
                    "/principal/students", "/principal/activity", "/submit", "/anonymous"):
            self.assertEqual(aiml.get(url).status_code, 403, url)
        cs_row = db.query("SELECT id FROM complaints WHERE tracking_id = ?", (other,))[0]["id"]
        labels = {"category": "Lab & IT", "priority": "Medium", "status": "Resolved",
                  "action": "review", "review": "Trying another department."}
        r = post(aiml, f"/staff/complaints/{cs_row}", labels, "/staff/complaints")
        self.assertEqual(r.status_code, 404)

        post(aiml, f"/staff/complaints/{row['id']}", {
            "category": "Ragging & Harassment", "priority": "High", "status": "Pending",
            "action": "review", "review": "The committee has been informed."}, "/staff/complaints")
        r = post(app.test_client(), "/track", {"tracking_id": anon.lower()})
        self.assertIn("The committee has been informed", r.text)
        self.assertIn("In Progress", r.text)
        self.assertNotIn("AIREG1", r.text)
        r = post(app.test_client(), "/track", {"tracking_id": named})
        self.assertNotIn("bus is late", r.text)  # named complaints are not public

        everything = head.get("/principal/complaints").text
        for wanted in (named, anon, other):
            self.assertIn(wanted, everything)
        self.assertIn("aiml (staff)", head.get("/principal/activity").text)
        post(head, f"/principal/complaints/{cs_row}", {
            "category": "Lab & IT", "priority": "Medium", "status": "Pending",
            "department": "AI & ML", "action": "verify", "review": ""}, "/principal/complaints")
        self.assertIn(other, aiml.get("/staff/complaints").text)
        cs, _ = login("/staff/login", "cs")
        self.assertNotIn(other, cs.get("/staff/complaints").text)

        second = student("CSREG1", "Computer Science")
        self.assertNotIn("bus is late", second.get("/?track=" + named).text)
        self.assertEqual(second.get("/principal/complaints").status_code, 403)

        staff_id = db.query("SELECT id FROM staff WHERE username = 'aiml'")[0]["id"]
        post(head, "/principal/staff", {"id": str(staff_id), "department": "AI & ML", "password": ""})
        self.assertEqual(aiml.get("/staff/complaints").status_code, 302)  # disabled: logged out

        post(head, "/logout", {}, "/principal/insights")
        self.assertEqual(head.get("/principal/insights").status_code, 302)
        self.assertEqual(app.test_client().post("/anonymous", data={}).status_code, 400)
        for url in ("/", "/login", "/register", "/staff/login", "/principal/login", "/anonymous", "/track"):
            r = app.test_client().get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertNotIn("judgement", r.text)

    def test_upgrade_from_2_0_keeps_data(self):
        original, db.DB_PATH = db.DB_PATH, Path(TMP) / "v20.db"
        try:
            conn = sqlite3.connect(db.DB_PATH)
            conn.executescript(db.SCHEMA.split("CREATE TABLE IF NOT EXISTS principals")[0])
            conn.execute("INSERT INTO students VALUES (1,'A','R1','a@b.co','English',2,'x','2026-01-01')")
            conn.execute("INSERT INTO staff VALUES (1,'oldstaff','x','2026-01-01')")
            conn.execute("INSERT INTO complaints (tracking_id, student_id, complaint_text, predicted_category, "
                         "predicted_priority, confidence, submitted_at) VALUES "
                         "('CS-2026-AAAA',1,'Old','Hostel','Low',0.9,'2026-01-01')")
            conn.commit()
            conn.close()
            db.init_db()
            db.init_db()
            row = db.get_complaints()[0]
            self.assertEqual((row["tracking_id"], row["department"], row["is_anonymous"]),
                             ("CS-2026-AAAA", "English", 0))
            self.assertEqual(db.query("SELECT username, active FROM staff")[0]["active"], 1)
            self.assertTrue(Path(f"{db.DB_PATH}.v2-backup").exists())
        finally:
            db.DB_PATH = original


if __name__ == "__main__":
    unittest.main()
