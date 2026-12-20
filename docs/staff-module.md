# Staff Module

| | |
|---|---|
| **Module** | Staff Module (Member 3) |
| **Branch** | `feature/staff-module` (started from the finished Student Module, `01da978`) |
| **Document date** | 2026-12-19 |
| **Data** | Real Firebase login and PostgreSQL data only. There is no preview mode and no sample data. |
| **Database** | The existing 7 tables. No migration was needed. |

**In short:** a student submits a complaint, somebody assigns it to a staff member, and the staff member
adds notes and changes the status. The student sees every change.

The first-time set-up (Python, `.env`, Firebase, database tables) is explained in
[student-module-integration.md](student-module-integration.md) (Parts F and G).

## Run the application

In PowerShell, from the project folder:

```powershell
.venv\Scripts\python.exe run.py
```

Then open `http://localhost:5000/login`. Students and staff use the **same login page**. Press `Ctrl+C` in
PowerShell to stop the application.

## 1. What staff can do

| Page | Address | Purpose |
|---|---|---|
| Login | `/login` | E-mail and password. Staff are sent to the dashboard. **Log out** is at the top of every page. |
| Dashboard | `/staff/` | Name, department, counts by status, the oldest complaints to work on, latest updates |
| Assigned Complaints | `/staff/complaints` | Search, filter by status and category, sort |
| Complaint details | `/staff/complaints/<id>` | Details, update history, and the form for a note and/or a new status |

Staff see and change **only** complaints that are currently assigned to them. Every other complaint looks
like one that does not exist (`404`). After a reassignment the previous staff member loses access.

### Adding an update

1. Open a complaint from the dashboard or from Assigned Complaints.
2. Under **Add an update**, write a note (remark), choose a new status, or do both.
3. Press **Save update**. The update appears in the history, and the student can see it immediately.

| Current status | Staff can change it to |
|---|---|
| Open | In Progress |
| In Progress | Resolved (a note is required) |
| Resolved | Closed, or back to In Progress |
| Closed | Nothing: a closed complaint is final |

## 2. Decisions (approved 2026-12-19)

| # | Decision |
|---|---|
| 1 | Complaints are assigned by an admin ([admin-module.md](admin-module.md)) or with the command `assign-complaint` (Section 4). |
| 2 | Only the status changes in the table in Section 1 are allowed. **Closed is final.** |
| 3 | A note is required when a complaint is changed to **Resolved**. Otherwise a note, a status change, or both. |
| 4 | There are no private notes: the student can read every note, and the form says so. |
| 5 | Staff see the student's **name** only, not the e-mail. |
| 6 | Only the current assignee has access. |
| 7 | The login page asks `GET /api/me` for the role and opens `/student/` or `/staff/`. |
| 8 | The staff pages have their own scripts, so changing them cannot break the Student Module. |

## 3. How it works

### Login by role
1. Firebase checks the e-mail and password in the browser.
2. `login.js` asks `GET /api/me`. The server verifies the token and reads the role from the `users` table.
3. Students go to `/student/`, staff to `/staff/`, admins to `/admin/`. `?next=` is followed only inside the pages
   of that role.

This only chooses which page to **open**. The Student API and the Staff API check the role again on every request.

### API (`app/routes/staff.py`)

| Request | Answer |
|---|---|
| `GET /api/me` (in `app/routes/users.py`) | `{ "user": { "full_name", "email", "role" } }` |
| `GET /api/staff/me` | `{ "staff": { "full_name", "email", "department" } }` |
| `GET /api/staff/complaints` | `{ "complaints": [...] }`, newest first |
| `GET /api/staff/complaints/<id>` | `{ "complaint": {...} }`, including `updates` and `next_statuses` |
| `POST /api/staff/complaints/<id>/updates` | `201` with the changed complaint |

Body of the `POST`:

```json
{ "note": "Cable replaced.", "new_status": "Resolved", "current_status": "In Progress" }
```

`new_status` is `null` for a note only. `current_status` is the status the page was showing.

| Code | Meaning |
|---|---|
| `400` | Invalid input: `{ "errors": { "note" or "new_status": "message" } }` |
| `401` / `403` | Not logged in / not a registered staff member |
| `404` | Does not exist, or is not assigned to this staff member |
| `409` | The complaint has changed since the page was opened, or it is closed. Nothing was saved. |
| `503` | Firebase cannot be reached, so the login could not be checked. Nothing was saved. |

The history row, the new status and `updated_at` are saved in **one transaction**. The complaint row is locked
while saving, so an update and a reassignment cannot happen at the same moment.

## 4. Assigning a complaint

Normally an admin does this on the complaint's page ([admin-module.md](admin-module.md), Section 3). There is also a
command, which is useful when there is no admin account yet:

```powershell
.venv\Scripts\python.exe -m flask --app run.py assign-complaint 2 staff.member@university.edu
```

`2` is the complaint number. Running it again with another staff member **reassigns** the complaint and keeps the
old assignment as history. The command refuses (and changes nothing) if:
- the complaint does not exist or is closed;
- the person is not Staff, or works in a different department from the complaint's category;
- the person's Firebase account is disabled or deleted.

The admin page and the command both use `assign_complaint()` in `app/assign.py`, so the rules exist only once.
The command leaves `assigned_by` empty, because nobody is logged in there.

## 5. Adding a staff account

1. Create the person in the Firebase Console (Authentication → Users) and copy the **User UID**.
2. Add a `users` row with that `firebase_uid`, the `full_name`, the `email` in lower case, the role `Staff` and a
   `department_id`. The database refuses Staff without a department.

## 6. Files

| File | Purpose |
|---|---|
| `app/routes/staff.py` | Staff pages and Staff API |
| `app/routes/users.py` | `GET /api/me` |
| `app/assign.py` | `assign_complaint()` and the command |
| `app/templates/staff_base.html`, `staff_dashboard.html`, `staff_complaints.html`, `staff_complaint_detail.html` | Pages |
| `app/static/js/staff-common.js` | Login check, API requests, shared helpers |
| `app/static/js/staff-dashboard.js`, `staff-complaints.js`, `staff-complaint-detail.js` | Page scripts |
| `tests/test_staff_api.py`, `test_staff_pages.py`, `test_assign_complaint.py` | Tests |

Changed shared files: `app/__init__.py` (registers the new parts) and `app/static/js/login.js` (login by role).
The look comes from `student.css`, which both modules share.

## 7. How to test the Staff Module

### Automated tests

They use a temporary database and a simulated login, so they never touch real data.

```powershell
.venv\Scripts\python.exe -m pytest
```

Only the Staff Module:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_staff_api.py tests/test_staff_pages.py tests/test_assign_complaint.py
```

### By hand

You need one Student account and one Staff account (Section 5).

1. Log in as the student, submit a complaint for the staff member's department, and note its number.
2. Assign it with the command in Section 4.
3. Log in as the staff member. The complaint is on the dashboard.
4. Open it, add a note, and change the status to In Progress.
5. Log in as the student again: the note, the new status and the staff member's name are visible.
6. As the staff member, open `/staff/complaints/<number>` of a complaint that is **not** assigned to you. It must
   say "Complaint not found".

Tip: one browser keeps one login per address. Use a private window for the second account to stay logged in as both.

### What has been tested

| Check | How it was tested (2026-12-19) |
|---|---|
| Access rules, status rules, validation, transactions, assignment rules | Automated tests (temporary database, simulated login) |
| Same rules, history and row locks on PostgreSQL | The real database, in a transaction that was rolled back |
| Login by role, all pages, saving, outdated page, expired login, reassignment, logout, mobile layout | Browser, with a temporary database and a stand-in for Google's Firebase library |
| Real student and staff logins, redirect by role, dashboard, assigned complaint, note, Open → In Progress → Resolved, the student sees both changes, an unassigned complaint is refused, logout | Real Firebase accounts and the real PostgreSQL database |
| Expired login | Automated tests and the stand-in library only, not with a real account |

## 8. Not included

- Private staff notes (these would need a new database column).
- E-mail or other notifications, and file attachments.
