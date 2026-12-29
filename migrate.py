"""Create the database, or upgrade a version 1 or 2.0 database without losing records.

Run manually:  python migrate.py   (the app also runs it on start)
"""
import shutil
from contextlib import closing

import database as db


def migrate():
    with closing(db.connect()) as conn:
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(complaints)")]
        old = bool(columns) and "tracking_id" not in columns
        if old:
            shutil.copy(db.DB_PATH, f"{db.DB_PATH}.v1-backup")
        upgrade = "tracking_id" in columns and "is_anonymous" not in columns
        if upgrade:
            shutil.copy(db.DB_PATH, f"{db.DB_PATH}.v2-backup")
        with conn:  # one transaction: all or nothing
            conn.execute("BEGIN")
            if old:
                conn.execute("ALTER TABLE complaints RENAME TO complaints_v1")
            for statement in db.SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
            if old:
                rows = conn.execute("SELECT * FROM complaints_v1").fetchall()
                for r in rows:
                    verified = r["verified"]
                    conn.execute(
                        "INSERT INTO complaints (id, tracking_id, complaint_text, predicted_category, "
                        "predicted_priority, confidence, needs_review, verified_category, "
                        "verified_priority, submitted_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (r["id"], db.new_tracking_id(), r["complaint"], r["category"], r["priority"],
                         r["confidence"], r["review"], r["category"] if verified else None,
                         r["priority"] if verified else None, r["created_at"]))
                conn.execute("DROP TABLE complaints_v1")
                print(f"Migrated {len(rows)} old complaint(s).")
            for table, column, definition in db.NEW_COLUMNS:  # fixed names from our own code
                if column not in [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            conn.execute("UPDATE complaints SET department = (SELECT department FROM students "
                         "WHERE students.id = complaints.student_id) "
                         "WHERE department IS NULL AND student_id IS NOT NULL AND id NOT IN "
                         "(SELECT complaint_id FROM activity)")


if __name__ == "__main__":
    migrate()
    print("Database is ready:", db.DB_PATH)
