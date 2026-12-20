# Admin Module

| | |
|---|---|
| **Module** | Admin Module |
| **Branch** | `feature/admin-module` (started from the finished Staff Module, `cfea6a5`) |
| **Document date** | 2026-12-20 |
| **Data** | Real Firebase login and PostgreSQL data only. There is no sample data. |
| **Database** | The existing 7 tables. No migration was needed. |

**In short:** students submit complaints, the **admin decides who works on them**, and staff do the work. The admin
sees everything, but cannot change a complaint's status or write remarks.

| Phase | Content | State |
|---|---|---|
| 1 | Admin login and access rules | Built |
| 2 | Dashboard, complaints, assignment, staff | Built (this document) |
| Later | Adding users and changing roles, categories, departments, reports | Not started |

## 1. Run the application

The first-time set-up (Python, `.env`, Firebase, database tables) is in the [README](../README.md). Then, in
PowerShell, from the project folder:

```powershell
.venv\Scripts\python.exe run.py
```

Open `http://localhost:5000/login`. Students, staff and admins use the **same login page**; the role in the
database decides which pages open.

### Adding the first admin account

There is no sign-up page, and nobody becomes an admin automatically. This is done once, by hand:

1. In the Firebase Console, open **Authentication → Settings → User actions** and switch off **Enable create
   (sign-up)**. Otherwise strangers could create Firebase accounts. They would still get `403` from CampusConnect.
2. Open **Authentication → Users → Add user**. Choose the password there. The application never sees or stores it.
3. Copy the **User UID** of the new user.
4. Add one row to the `users` table with that `firebase_uid`, the `full_name`, the `email` in lower case and the
   role `Admin`. Leave `department_id` empty: the database refuses an admin with a department.

## 2. Pages

| Page | Address | What the admin can do |
|---|---|---|
| Dashboard | `/admin/` | See the number of complaints per status, how many are unassigned, and the 5 newest |
| Complaints | `/admin/complaints` | See all complaints, search, filter and sort them |
| Complaint details | `/admin/complaints/<number>` | Read the complaint and both histories, assign or reassign it |
| Staff | `/admin/staff` | See all staff with their department, account and workload; search and filter |
| Staff details | `/admin/staff/<id>` | See current and earlier complaints; correct the name or department |

### Search and filters (complaints)

- **Search** finds a complaint number, a title, a student's name or a student's e-mail. Capital letters do not
  matter. `#2` finds only complaint 2; `2` also finds number 12 and "Lab 2".
- **Filters:** department, category, status, assigned/unassigned. All filters and the search work **together**.
- **Sorting:** newest first, oldest first, recently updated.
- The filters are also in the address bar, so a page refresh keeps them.

The server does the filtering, in one SQL query. The staff list is short, so it is filtered in the browser.

## 3. Assigning a complaint

1. Open the complaint. The **Assign** box lists the staff members of the complaint's department, with their number
   of active (Open or In Progress) complaints.
2. Choose a person and click **Assign**.
3. To change it later, do the same again: the button is now called **Reassign**.

What happens in the database, in **one transaction**:

1. The complaint and the staff member's row are locked, so nobody else can change them at the same moment.
2. The old assignment gets an end date (`unassigned_at`). It is never deleted.
3. A new assignment is added, with the admin in `assigned_by_id`.

The previous staff member can no longer open the complaint. The status does not change.

**The server refuses** the assignment, and changes nothing, if:

| Rule | Answer |
|---|---|
| No valid staff member was sent | 400 |
| The person is a Student or an Admin, or does not exist | 400 |
| The person works in another department | 400 |
| The complaint is closed, or already assigned to this person | 400 |
| The person's Firebase account is disabled or deleted | 400 |
| The complaint does not exist | 404 |
| Firebase cannot be asked whether the account is active | 503 |

The browser also hides wrong choices, but that is only for convenience. The real checks are in Python
(`app/assign.py` and `app/routes/admin.py`).

**Why ask Firebase?** The database has no "active" column. An account is switched off in the Firebase Console
(Authentication → Users → Disable account), and then the login is refused. The application only **reads** this.

The command `assign-complaint` still works and uses the same function. It also refuses disabled accounts. If it
cannot reach Firebase, it shows a warning and continues.

## 4. Staff members

The admin can correct a **name** and change a **department**.

The department can only change when all complaints assigned to this person are **closed**. Otherwise a staff member
of one department would still hold complaints of another one. The page says how many must be reassigned first.

The e-mail, the role and the Firebase UID cannot be changed here, and nobody can be deleted.

## 5. Who may do what

| | Student | Staff | Admin |
|---|---|---|---|
| Submit a complaint | Yes | No | No |
| Read complaints | Own | Assigned to them | All |
| Change a status, write a note | No | Assigned to them | **No** |
| Assign and reassign | No | No | **Yes** |
| Edit staff name and department | No | No | **Yes** |
| Delete complaints, assignments, history or users | No | No | No |

How it is protected:

- `require_logged_in_admin()` runs before **every** Admin API request. It checks the Firebase token and then reads
  the role from PostgreSQL. A role sent by the browser or written in the token is ignored.
- No login → `401`. Any other role, or no CampusConnect account → `403`.
- The only two writing endpoints are "assign" and "edit staff". A test fails if somebody adds another one by accident.
- The HTML pages contain no data. They are filled from the API after the login check.
- Text from users is always shown as text, never as HTML, so scripts in a complaint cannot run.

## 6. API (`app/routes/admin.py`)

| Request | Answer |
|---|---|
| `GET /api/admin/me` | `{ admin: { full_name, email } }` |
| `GET /api/admin/dashboard` | `{ total, by_status, unassigned, staff, latest }` |
| `GET /api/admin/complaint-options` | `{ departments, categories, statuses }` for the filters |
| `GET /api/admin/complaints` | `{ complaints, total }` |
| `GET /api/admin/complaints/<id>` | `{ complaint }` with `updates`, `assignments` and `eligible_staff` |
| `POST /api/admin/complaints/<id>/assignments` | Body `{ "staff_id": 11 }` → `201 { complaint }` |
| `GET /api/admin/staff` | `{ staff, departments }` |
| `GET /api/admin/staff/<id>` | `{ staff }` with all `assignments` |
| `PATCH /api/admin/staff/<id>` | Body `{ "full_name": "...", "department_id": 1 }` → `{ staff }` |

Filters of the list: `?q=` `department=<id>` `category=<id>` `status=<name>` `assigned=yes|no`
`sort=newest|oldest|updated`.

Errors are always `{ "error": "..." }`. The edit form also gets `errors` for each field, and `409` when the department
cannot change now. A database error is written to the server log; the browser only gets a general message.

## 7. Files

| File | Purpose |
|---|---|
| `app/routes/admin.py` | Admin pages and Admin API |
| `app/assign.py` | `assign_complaint()`: the only place that writes assignments |
| `app/firebase_auth.py` | `inactive_firebase_uids()`: which accounts are disabled or deleted |
| `app/templates/admin_*.html` | Layout and pages |
| `app/static/js/admin-common.js` | Login check, API requests, shared helpers |
| `app/static/js/admin-*.js` | One script per page |
| `app/static/css/admin.css` | Tables only; everything else comes from `student.css` |
| `tests/test_admin_*.py` | Tests |

## 8. Testing

### Automated tests

They use a temporary database and a simulated login, so they never touch real data or real Firebase.

```powershell
.venv\Scripts\python.exe -m pytest
```

Only the Admin Module:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_admin_api.py tests/test_admin_pages.py tests/test_admin_complaints.py tests/test_admin_staff.py
```

### By hand

You need one account of each role (Section 1).

1. Log in as the student and submit a complaint.
2. Log in as the admin. The dashboard says that a complaint is not assigned.
3. Find it with the search, open it and assign it.
4. Log in as that staff member: the complaint is on the dashboard.
5. As the student or the staff member, open `/admin/`. It must say "Only administrators can use this page."

Tip: one browser keeps one login per address. Use a private window for a second account.

### What has been tested (2026-12-20)

| Check | How it was tested |
|---|---|
| Access rules, search, filters, sorting, details, assignment, disabled accounts, staff editing, "nothing changed" after a refusal | **Mocked:** 205 automated tests for all modules (temporary database, simulated login and Firebase) |
| The same rules, SQL search, history and row locks | **Real PostgreSQL**, 31 checks, in a transaction that was rolled back; simulated login |
| Finding out whether an account is active | **Real Firebase**, read-only, with the two existing accounts. Not tried with an account that is really disabled |
| All admin pages, filters, assigning, error messages, expired login, logout, mobile layout | Browser, with a temporary database and a **stand-in** for Google's Firebase library |
| Real admin login, dashboard, search, filters, details, staff pages, refused requests, Student and Staff pages refused | **Real Firebase account and the real database** |
| Real logout: back to the login page; afterwards all admin pages lead to the login page and all admin API requests get `401` | **Real Firebase account and the real database** |
| Assign and reassign by the real admin to the real staff member; the history names the admin; the previous person loses access | **Real PostgreSQL**, 12 checks with a temporary complaint, rolled back; simulated login. No permanent assignment was made from the admin page yet |

## 9. Limits

- Adding users, changing roles, categories, departments and reports belong to later phases.
- The complaint list is not divided into pages. This is fine for a university project, not for many thousands of rows.
- If two admins reassign the same complaint one after the other, the last one counts. Both are in the history.
- There are no notifications: staff see new complaints when they open their dashboard.
