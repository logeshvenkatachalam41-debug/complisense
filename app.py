"""CompliSense 2.1 - AI-powered college complaint management.  Run:  python app.py"""
import os
import re
import secrets
import threading
import webbrowser
from collections import Counter
from datetime import timedelta
from functools import wraps
from pathlib import Path
from sqlite3 import IntegrityError

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import accounts
import database as db
from engine import DEPARTMENTS, Engine
from preprocess import clean_text

PRIORITIES = ["High", "Medium", "Low"]
STUDENT_DEPARTMENTS = accounts.DEPARTMENTS
TABLES = {"student": "students", "staff": "staff", "principal": "principals"}
DUMMY_HASH = generate_password_hash(secrets.token_hex(8))


def secret_key():
    """From the environment, otherwise a random key created once on this computer."""
    if os.environ.get("COMPLISENSE_SECRET_KEY"):
        return os.environ["COMPLISENSE_SECRET_KEY"]
    path = Path(__file__).parent / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


app = Flask(__name__)
app.config.update(SECRET_KEY=secret_key(), MAX_CONTENT_LENGTH=64 * 1024,
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=2))
db.init_db()
engine = Engine()


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def security():
    if request.method == "POST":
        sent = request.form.get("csrf", "").encode()
        if not session.get("csrf") or not secrets.compare_digest(sent, session["csrf"].encode()):
            abort(400, "Form expired. Go back, refresh the page and try again.")
    g.user, g.role = None, session.get("role")
    if g.role in TABLES:
        table = TABLES[g.role]  # fixed names, not user input
        rows = db.query(f"SELECT * FROM {table} WHERE id = ?", (session.get("uid"),))
        if rows and (g.role != "staff" or rows[0]["active"]):
            g.user = rows[0]
        else:
            session.clear()
            g.role = None


@app.after_request
def headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


LOGIN_PAGES = {"student": "login", "staff": "staff_login", "principal": "principal_login"}


def only(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for(LOGIN_PAGES[role]))
            if g.role != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def sign_in(role, user_id):
    session.clear()  # new session on login
    session.permanent = True
    session.update(role=role, uid=user_id)


@app.route("/")
def home():
    if g.role in ("staff", "principal"):
        return redirect(url_for(f"{g.role}_insights"))
    if g.role != "student":
        return render_template("home.html")
    rows = db.get_complaints(g.user["id"])
    counts = Counter(r["status"] for r in rows)
    tracking = request.args.get("track", "")
    found = db.find_tracking(tracking, g.user["id"]) if tracking else None
    return render_template("dashboard.html", counts=counts, total=len(rows),
                           statuses=db.STATUSES, tracking=tracking, found=found)


# ---------- accounts ----------
def check_registration(f):
    if not 2 <= len(f["name"]) <= 80:
        return "Enter your full name."
    if not re.fullmatch(r"[A-Za-z0-9/-]{4,20}", f["register_number"]):
        return "Register number: 4-20 letters or digits."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]) or len(f["email"]) > 120:
        return "Enter a valid email address."
    if f["department"] not in STUDENT_DEPARTMENTS or f["year"] not in "1 2 3 4 5".split():
        return "Choose department and year."
    if not 8 <= len(f["password"]) <= 128:
        return "Password must be 8 to 128 characters."
    if f["password"] != f["confirm"]:
        return "Passwords do not match."


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("home"))
    keys = ["name", "register_number", "email", "department", "year", "password", "confirm"]
    form = {k: request.form.get(k, "") for k in keys}
    for k in keys[:5]:
        form[k] = form[k].strip()
    error = None
    if request.method == "POST":
        error = check_registration(form)
        if not error:
            try:
                db.query("INSERT INTO students (name, register_number, email, department, year, "
                         "password_hash, created_at) VALUES (?,?,?,?,?,?,?)",
                         (form["name"], form["register_number"].upper(), form["email"].lower(),
                          form["department"], int(form["year"]),
                          generate_password_hash(form["password"]), db.now()))
                flash("Registration successful. Please login.")
                return redirect(url_for("login"))
            except IntegrityError:
                error = "This register number or email is already registered."
    return render_template("register.html", form=form, error=error,
                           departments=STUDENT_DEPARTMENTS)


def login_page(role, sql):
    if g.user:
        return redirect(url_for("home"))
    error = None
    if request.method == "POST":
        name = request.form.get("username", "").strip()
        rows = db.query(sql, (name,) * sql.count("?"))
        stored = rows[0]["password_hash"] if rows else DUMMY_HASH
        if check_password_hash(stored, request.form.get("password", "")) and rows:
            if role == "staff" and not rows[0]["active"]:
                error = "This account is disabled. Contact the Principal."
            elif role == "staff" and not rows[0]["department"]:
                error = "No department is assigned yet. Ask the Principal to assign one."
            else:
                sign_in(role, rows[0]["id"])
                return redirect(url_for("home"))
        else:
            error = "Wrong login details."
    no_principal = role == "principal" and not db.query("SELECT 1 FROM principals LIMIT 1")
    return render_template("login.html", role=role, error=error, no_principal=no_principal)


@app.route("/login", methods=["GET", "POST"])
def login():
    return login_page("student", "SELECT * FROM students WHERE register_number = ? OR email = ?")


@app.route("/staff/login", methods=["GET", "POST"])
def staff_login():
    return login_page("staff", "SELECT * FROM staff WHERE username = ?")


@app.route("/principal/login", methods=["GET", "POST"])
def principal_login():
    return login_page("principal", "SELECT * FROM principals WHERE username = ?")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


# ---------- complaint submission ----------
def analyse_and_save(student_id, department, text):
    """Returns (result, error). Used by both named and anonymous submission."""
    if len(clean_text(text).split()) < 2 or len(text) > 1000:
        return None, "Please describe the complaint in English, in a short sentence (up to 1000 characters)."
    if not engine.recognised(text):
        return None, "The model does not recognise these words. Please describe the problem differently."
    result = engine.analyse(text)
    # Only the number of similar reports is shown, never anyone else's text.
    earlier = [{"complaint": r["complaint_text"]} for r in db.get_complaints()[:500]]
    result["similar"] = len(engine.similar(text, earlier, limit=500))
    result["tracking_id"] = db.save_complaint(
        student_id, department, text, result["category"], result["priority"],
        result["confidence"], result["review"])
    return result, None


@app.route("/submit", methods=["GET", "POST"])
@only("student")
def analyse():
    text, result, error = "", None, None
    if request.method == "POST":
        text = request.form.get("complaint", "").strip()
        result, error = analyse_and_save(g.user["id"], g.user["department"], text)
    return render_template("analyse.html", anonymous=False, text=text, result=result, error=error,
                           departments=STUDENT_DEPARTMENTS)


@app.route("/anonymous", methods=["GET", "POST"])
def anonymous():
    if g.role in ("staff", "principal"):
        abort(403)
    text, result, error, department = "", None, None, ""
    if request.method == "POST":
        text = request.form.get("complaint", "").strip()
        department = request.form.get("department", "")
        if department not in STUDENT_DEPARTMENTS:
            error = "Choose the department that should handle this."
        else:
            # Never pass g.user here, even if a student is logged in.
            result, error = analyse_and_save(None, department, text)
    return render_template("analyse.html", anonymous=True, text=text, result=result, error=error,
                           departments=STUDENT_DEPARTMENTS, department=department)


@app.route("/track", methods=["GET", "POST"])
def track():
    tracking, found, events = "", None, []
    if request.method == "POST":  # POST keeps the ID out of the address bar and server log
        tracking = request.form.get("tracking_id", "").strip()[:40]
        found = db.find_anonymous(tracking)
        if found:
            events = db.get_activity(found["id"])
    return render_template("track.html", tracking=tracking, found=found, events=events,
                           searched=request.method == "POST")


@app.route("/my-complaints")
@only("student")
def my_complaints():
    return render_template("my_complaints.html", rows=db.get_complaints(g.user["id"]))


# ---------- staff and principal ----------
def complaint_list(department, selected_department=""):
    selected = request.args.get("status", "")
    rows = [r for r in db.get_complaints(department=department)
            if selected not in db.STATUSES or r["status"] == selected]
    if selected_department:
        wanted = None if selected_department == "Unassigned" else selected_department
        rows = [r for r in rows if r["department"] == wanted]
    order = {p: i for i, p in enumerate(PRIORITIES)}
    rows.sort(key=lambda r: (r["status"] == "Resolved", order[r["priority"]], -r["id"]))
    return render_template("history.html", rows=rows, categories=DEPARTMENTS, priorities=PRIORITIES,
                           statuses=db.STATUSES, selected=selected, departments=STUDENT_DEPARTMENTS,
                           selected_department=selected_department)


def apply_update(row):
    f = request.form
    category, priority, status = f.get("category"), f.get("priority"), f.get("status")
    review = f.get("review", "").strip()
    if category not in DEPARTMENTS or priority not in PRIORITIES or status not in db.STATUSES:
        abort(400)
    new_department = row["department"]
    if g.role == "principal":  # only the Principal can move a complaint to another department
        new_department = f.get("department") or None
        if new_department and new_department not in STUDENT_DEPARTMENTS:
            abort(400)
    back = url_for("history" if g.role == "staff" else "principal_complaints",
                   status=f.get("filter") or None, department=f.get("department_filter") or None,
                   _anchor=f"c{row['id']}")
    staff_id = g.user["id"] if g.role == "staff" else None
    reviewing = f.get("action") == "review"
    if reviewing and not 5 <= len(review) <= 2000:
        flash("Review must be 5 to 2000 characters. Nothing was saved.")
        return redirect(back)
    # A review never resolves a complaint by itself: only the chosen status does.
    if reviewing and status == "Pending" and row["status"] == "Pending":
        status = "In Progress"

    done = []
    if reviewing:
        db.save_review(row["id"], review, status, staff_id)
        done.append("Response added" if not row["staff_review"] else "Response updated")
    if not reviewing or (category, priority) != (row["category"], row["priority"]):
        db.verify(row["id"], category, priority, status, staff_id)
        done.append("Category and priority verified")
    if status != row["status"]:
        done.append(f"Status changed to {status}")
    if new_department != row["department"]:
        db.query("UPDATE complaints SET department=? WHERE id=?", (new_department, row["id"]))
        done.append(f"Assigned to {new_department or 'no department'}")
    db.log(row["id"], g.role, g.user["username"], "; ".join(done))
    flash(f"{row['tracking_id']}: saved. Status is {status}.")
    return redirect(back)


@app.route("/staff/complaints")
@only("staff")
def history():
    return complaint_list(g.user["department"] or "")


@app.route("/staff/complaints/<int:complaint_id>", methods=["POST"])
@only("staff")
def update_complaint(complaint_id):
    row = db.get_complaint(complaint_id)
    if row is None or row["department"] != g.user["department"]:
        abort(404)  # other departments' complaints do not exist for this user
    return apply_update(row)


@app.route("/principal/complaints")
@only("principal")
def principal_complaints():
    return complaint_list(None, request.args.get("department", ""))


@app.route("/principal/complaints/<int:complaint_id>", methods=["POST"])
@only("principal")
def principal_update(complaint_id):
    return apply_update(db.get_complaint(complaint_id) or abort(404))


def performance():
    """One line of figures per department, for the Principal."""
    rows = db.get_complaints()
    result = []
    for name in STUDENT_DEPARTMENTS + [None]:
        mine = [r for r in rows if r["department"] == name]
        if name is None and not mine:
            continue
        count = Counter(r["status"] for r in mine)
        result.append({"name": name or "Unassigned", "total": len(mine), "status": count,
                       "responded": sum(bool(r["staff_review"]) for r in mine),
                       "rate": round(100 * count["Resolved"] / len(mine)) if mine else None,
                       "staff": db.query("SELECT COUNT(*) FROM staff WHERE department = ? AND active = 1",
                                         (name,))[0][0]})
    return result


def dashboard_page(department):
    rows = db.get_complaints(department=department)
    status = Counter(r["status"] for r in rows)
    months = sorted(Counter(r["submitted_at"][:7] for r in rows).items())[-12:]
    text_rows = [{"complaint": r["complaint_text"], "category": r["category"]} for r in rows[:500]]
    charts = [
        ("Category-wise", Counter(r["category"] for r in rows).most_common()),
        ("Priority-wise", [(p, sum(r["priority"] == p for r in rows)) for p in PRIORITIES]),
    ]
    if department is None:
        charts.append(("Department-wise",
                       Counter(r["department"] or "Unassigned" for r in rows).most_common()))
    return render_template(
        "insights.html", title=department or "All departments", total=len(rows), status=status,
        statuses=db.STATUSES, charts=charts, months=months,
        peak=max([n for _, n in months], default=1), review=sum(r["needs_review"] for r in rows),
        anonymous=sum(r["is_anonymous"] for r in rows), recent=rows[:5],
        recurring=engine.recurring(text_rows),
        performance=performance() if department is None else None)


@app.route("/staff/insights")
@only("staff")
def staff_insights():
    return dashboard_page(g.user["department"] or "")


@app.route("/principal/insights")
@only("principal")
def principal_insights():
    return dashboard_page(None)


@app.route("/principal/staff", methods=["GET", "POST"])
@only("principal")
def manage_staff():
    if request.method == "POST":
        f = request.form
        try:
            if f.get("id"):
                accounts.update_staff(f.get("id"), f.get("department", ""),
                                      f.get("password", ""), bool(f.get("active")))
                flash("Staff account updated.")
            else:
                accounts.create_staff(f.get("username", ""), f.get("password", ""),
                                      f.get("department", ""))
                flash("Staff account created.")
        except ValueError as error:
            flash(str(error))
        return redirect(url_for("manage_staff"))
    staff = db.query("SELECT id, username, department, active FROM staff ORDER BY department, username")
    covered = {s["department"] for s in staff if s["active"]}
    return render_template("staff_accounts.html", staff=staff, departments=STUDENT_DEPARTMENTS,
                           missing=[d for d in STUDENT_DEPARTMENTS if d not in covered])


@app.route("/principal/students")
@only("principal")
def students():
    # Account list only: it has no link to anonymous complaints.
    rows = db.query("SELECT name, register_number, department, year, created_at FROM students "
                    "ORDER BY department, register_number")
    return render_template("students.html", rows=rows)


@app.route("/principal/activity")
@only("principal")
def activity():
    return render_template("activity.html", events=db.get_activity())


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def problem(error):
    return render_template("error.html", error=error), error.code


if __name__ == "__main__":
    if not db.query("SELECT 1 FROM principals LIMIT 1"):
        print("\nNo Principal account yet. Run create_principal.bat once.\n")
    threading.Timer(1.5, webbrowser.open, ["http://127.0.0.1:5000"]).start()
    app.run()
