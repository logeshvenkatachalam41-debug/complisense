"""SQLite storage: students, staff, principal, complaints and activity log."""
import os
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

DB_PATH = Path(os.environ.get("COMPLISENSE_DB") or Path(__file__).parent / "complisense.db")
STATUSES = ["Pending", "In Progress", "Resolved"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    register_number TEXT NOT NULL UNIQUE COLLATE NOCASE,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    department TEXT NOT NULL,
    year INTEGER NOT NULL CHECK (year BETWEEN 1 AND 5),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracking_id TEXT NOT NULL UNIQUE,
    student_id INTEGER REFERENCES students(id),
    complaint_text TEXT NOT NULL,
    predicted_category TEXT NOT NULL,
    predicted_priority TEXT NOT NULL,
    confidence REAL NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    verified_category TEXT,
    verified_priority TEXT,
    staff_review TEXT,
    action_taken INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'In Progress', 'Resolved')),
    submitted_at TEXT NOT NULL,
    reviewed_at TEXT,
    staff_id INTEGER REFERENCES staff(id));
CREATE INDEX IF NOT EXISTS idx_complaints_student ON complaints(student_id);
CREATE TABLE IF NOT EXISTS principals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    actor_role TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at TEXT NOT NULL);
"""

# Columns added in version 2.1 (table, column, definition).
NEW_COLUMNS = [
    ("staff", "department", "TEXT"),
    ("staff", "active", "INTEGER NOT NULL DEFAULT 1"),
    ("complaints", "department", "TEXT"),
    ("complaints", "is_anonymous", "INTEGER NOT NULL DEFAULT 0"),
]

# Anonymous complaints have no student_id, so the join can never reveal a student.
SELECT = """SELECT c.*, s.name AS student_name, s.register_number,
    COALESCE(c.verified_category, c.predicted_category) AS category,
    COALESCE(c.verified_priority, c.predicted_priority) AS priority
    FROM complaints c LEFT JOIN students s ON s.id = c.student_id """


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def query(sql, args=()):
    """Run one parameterised statement. Returns rows, or the new row id."""
    with closing(connect()) as conn, conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else cur.lastrowid


def new_tracking_id(anonymous=False):
    prefix, size = ("AN", 6) if anonymous else ("CS", 4)
    return f"{prefix}-{datetime.now().year}-{secrets.token_hex(size).upper()}"


def init_db():
    from migrate import migrate
    migrate()


def log(complaint_id, role, name, action):
    query("INSERT INTO activity (complaint_id, actor_role, actor_name, action, created_at) "
          "VALUES (?,?,?,?,?)", (complaint_id, role, name, action, now()))


def save_complaint(student_id, department, text, category, priority, confidence, review):
    """student_id=None means anonymous: nothing about the sender is stored."""
    anonymous = student_id is None
    tracking_id = new_tracking_id(anonymous)
    complaint_id = query(
        "INSERT INTO complaints (tracking_id, student_id, department, is_anonymous, complaint_text, "
        "predicted_category, predicted_priority, confidence, needs_review, submitted_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (tracking_id, student_id, department, int(anonymous), text, category, priority,
         confidence, int(review), now()))
    log(complaint_id, "student", "Anonymous" if anonymous else "Student", "Complaint submitted")
    return tracking_id


def get_complaints(student_id=None, department=None):
    where, args = [], []
    if student_id is not None:
        where.append("c.student_id = ?")
        args.append(student_id)
    if department is not None:  # an empty string matches nothing, never everything
        where.append("c.department = ?")
        args.append(department)
    clause = "WHERE " + " AND ".join(where) + " " if where else ""
    return query(SELECT + clause + "ORDER BY c.id DESC", args)


def get_complaint(complaint_id):
    rows = query(SELECT + "WHERE c.id = ?", (complaint_id,))
    return rows[0] if rows else None


def find_tracking(tracking_id, student_id):
    """A student can only look up their own tracking ID."""
    rows = query(SELECT + "WHERE c.tracking_id = ? AND c.student_id = ?",
                 (tracking_id.strip().upper(), student_id))
    return rows[0] if rows else None


def find_anonymous(tracking_id):
    """Public lookup, limited to anonymous complaints."""
    rows = query(SELECT + "WHERE c.tracking_id = ? AND c.is_anonymous = 1",
                 (tracking_id.strip().upper(),))
    return rows[0] if rows else None


def get_activity(complaint_id=None):
    if complaint_id is not None:
        return query("SELECT * FROM activity WHERE complaint_id = ? ORDER BY id", (complaint_id,))
    return query("SELECT a.*, c.tracking_id, c.department FROM activity a "
                 "JOIN complaints c ON c.id = a.complaint_id ORDER BY a.id DESC LIMIT 200")


def verify(complaint_id, category, priority, status, staff_id):
    query("UPDATE complaints SET verified_category=?, verified_priority=?, status=?, "
          "needs_review=0, staff_id=COALESCE(?, staff_id) WHERE id=?",
          (category, priority, status, staff_id, complaint_id))


def save_review(complaint_id, review, status, staff_id):
    query("UPDATE complaints SET staff_review=?, action_taken=1, status=?, reviewed_at=?, "
          "staff_id=COALESCE(?, staff_id) WHERE id=?", (review, status, now(), staff_id, complaint_id))


def get_verified():
    """Staff-verified complaints, used as extra training data."""
    return [tuple(r) for r in query(
        "SELECT complaint_text, verified_category, verified_priority FROM complaints "
        "WHERE verified_category IS NOT NULL")]
