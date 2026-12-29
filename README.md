# CompliSense 2.1 - AI-Powered College Complaint Management System

## Run on Windows
1. Extract the zip and put the folder on the Desktop.
2. To keep old data, copy `complisense.db` from the old CompliSense_2.0 folder into this folder.
3. First time only (if a library is missing): `pip install -r requirements.txt`
4. Double-click `create_principal.bat` (or `python create_principal.py`).
5. Double-click `start.bat` (or `python app.py`). First run trains the models.
6. Login as Principal -> **Staff Accounts** -> create one account per department
   (or run `python create_staff.py`). Old 2.0 staff accounts need a department assigned here.

## Roles
| Role | Can do |
|---|---|
| Student | Register, submit, view and track own complaints |
| Department staff | Only own department: verify, respond, change status, insights |
| Principal | All complaints, reassign department, staff accounts, students, activity, performance |
| Anyone (anonymous) | Submit without name, track with the Tracking ID |

A named complaint goes to the student's department. An anonymous one goes to the department chosen
on the form. Category, priority and "suggested office" come from the AI engine.

## Anonymity: what it does and does not do
No student id, name, register number, email or IP is stored with an anonymous complaint, even if a
student is logged in. Tracking IDs are random. Limits: details typed in the text can identify a
person; on a very small department or a shared computer, timing or content may give hints.
A lost Tracking ID cannot be recovered. Anyone holding the ID can see that complaint's status.

## Test procedure
1. Student Login -> Register (AI & ML) -> Submit Complaint.
2. Anonymous Complaint (department AI & ML) -> save the AN- ID.
3. Staff Login (AI & ML account) -> both complaints visible -> write review -> Submit Review.
4. A Computer Science staff account must NOT see them.
5. Track -> enter AN- ID -> status and response visible.
6. Head Login -> Insights, Complaints, Activity -> everything visible, anonymous shows no identity.
Automated: `python -m unittest discover tests`

## Files
app.py (routes and roles), accounts.py, database.py, migrate.py, engine.py, train.py,
preprocess.py, create_principal.py, create_staff.py, templates/, static/, data/, tests/

## Limitations
- Training data is synthetic (494 complaints). English only.
- Local demo server: no HTTPS, no login or submission rate limiting, no password reset by email.
- Register numbers are not verified against college records.
