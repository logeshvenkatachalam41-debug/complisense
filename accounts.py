"""Creating and updating Principal and staff accounts."""
import re

from werkzeug.security import generate_password_hash

import database as db

DEPARTMENTS = ["AI & ML", "Computer Science", "Information Technology", "Data Science",
               "Electronics", "Commerce", "Management", "Mathematics", "English", "Other"]


def _check(username, password):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username):
        raise ValueError("Username: 3-30 letters, digits, dot, dash or underscore (no spaces).")
    if not 8 <= len(password) <= 128:
        raise ValueError("Password needs 8 to 128 characters.")


def create_staff(username, password, department):
    """New staff account. An existing username gets the new password and department."""
    username = username.strip()
    _check(username, password)
    if department not in DEPARTMENTS:
        raise ValueError("Choose a valid department.")
    db.query("INSERT INTO staff (username, password_hash, department, created_at) VALUES (?,?,?,?) "
             "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash, "
             "department=excluded.department, active=1",
             (username, generate_password_hash(password), department, db.now()))


def update_staff(staff_id, department, password, active):
    if department not in DEPARTMENTS:
        raise ValueError("Choose a valid department.")
    if password and not 8 <= len(password) <= 128:
        raise ValueError("Password needs 8 to 128 characters.")
    db.query("UPDATE staff SET department=?, active=? WHERE id=?", (department, int(active), staff_id))
    if password:
        db.query("UPDATE staff SET password_hash=? WHERE id=?",
                 (generate_password_hash(password), staff_id))


def create_principal(username, password):
    """There is one Principal. Using the same username again resets the password."""
    username = username.strip()
    _check(username, password)
    existing = db.query("SELECT username FROM principals")
    if existing and existing[0]["username"].lower() != username.lower():
        raise ValueError(f"A Principal account already exists: {existing[0]['username']}")
    db.query("INSERT INTO principals (username, password_hash, created_at) VALUES (?,?,?) "
             "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash",
             (username, generate_password_hash(password), db.now()))
