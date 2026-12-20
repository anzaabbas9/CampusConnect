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
| 2 | Dashboard, complaints, assignment, staff | Built |
| 3, step 1 | List of all users, with search and filters | Built |
| 3, step 2 | Create student and staff users; command `check-users` | Built; tested with one real student account and one real staff account |
| 3, step 3 | Edit users, change roles | Built; tested with one real account |
| 3, step 4 | Activate and deactivate accounts | Built; tested with one real student account and one real staff account |
| 4 | Departments and categories: add and rename | Built; tested with a temporary database. Renaming one category was also tested with the real database |
| 5 | Reports: summary, by department, by category | Built; tested with a temporary database, and read-only with the real database and a real admin login |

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
| Users | `/admin/users` | See all students, staff and admins; search and filter |
| Create user | `/admin/users/new` | Create a student or staff account (Section 5) |
| User details | `/admin/users/<id>` | Change the name, department or role; activate or deactivate the account (Section 6). Admins can only be viewed |
| Departments | `/admin/departments` | Add and rename departments and their categories (Section 6A). Nothing can be deleted |
| Reports | `/admin/reports` | See the numbers of a period: summary, by department and by category (Section 6B). Read-only |

### Search and filters (complaints)

- **Search** finds a complaint number, a title, a student's name or a student's e-mail. Capital letters do not
  matter. `#2` finds only complaint 2; `2` also finds number 12 and "Lab 2".
- **Filters:** department, category, status, assigned/unassigned. All filters and the search work **together**.
- **Sorting:** newest first, oldest first, recently updated.
- The filters are also in the address bar, so a page refresh keeps them.

The server does the filtering, in one SQL query. The staff list is short, so it is filtered in the browser.

### Search and filters (users)

- **Search** finds a name or an e-mail, or a part of it. Capital letters do not matter.
- **Filters:** role and department. Only staff have a department, so this filter never finds students or admins.
- The server does the filtering, because a university has many students. The filters are also in the address bar.

The **Account** column comes from Firebase, through `inactive_firebase_uids()`. It is not stored in PostgreSQL:

| Account | Meaning |
|---|---|
| Active | The person can log in |
| Inactive | The Firebase account is disabled or deleted, so the login is refused (the Staff page calls this "Disabled") |
| Unknown | Firebase did not answer. The list still works, and the page says so |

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

**Why ask Firebase?** The database has no "active" column. Whether an account is active is only stored in Firebase
(Section 6), so assigning a complaint only **reads** it there.

The command `assign-complaint` still works and uses the same function. It also refuses disabled accounts. If it
cannot reach Firebase, it shows a warning and continues.

## 4. Staff members

The admin can correct a **name** and change a **department**.

The department can only change when all complaints assigned to this person are **closed**. Otherwise a staff member
of one department would still hold complaints of another one. The page says how many must be reassigned first.

The e-mail and the Firebase UID never change, and nobody can be deleted. The role and the account are changed on the
user page (Section 6), which follows the same department rule.

## 5. Creating users

**Users → Create user.** The admin enters a name, an e-mail, a role and, for staff, a department. Before anything is
created, the page asks whether the e-mail address is right.

| Rule | Student | Staff |
|---|---|---|
| Name | Required, at most 100 characters | The same |
| E-mail | Required, valid format, not used yet. Saved in lower case without spaces around it | The same |
| Department | Must be empty | Required, one of the departments in the database |

An **Admin** cannot be created here. The server checks all rules again, whatever the browser sends. Other fields,
such as a password or a Firebase UID, are ignored.

### What happens (`app/user_accounts.py`)

1. The e-mail is searched in PostgreSQL and in Firebase. If it exists in one of them, nothing is created.
2. The Firebase account is created, **without a password**.
3. The `users` row is saved with exactly the UID of that account.
4. Firebase is asked to send its "choose a password" e-mail.

### Passwords

CampusConnect never creates, sees, stores or logs a password. The secret link goes from Firebase directly to the
user. It does not pass through our server: we use the Firebase request that **sends** the e-mail, not the SDK function
that returns the link.

**What you need for the e-mails:**

- A real mailbox for every new user. Whoever can read that mailbox can choose the password.
- No mail server and no new setting in `.env`: Firebase sends the e-mail.
- Optional: change the text in the Firebase Console (Authentication → Templates → Password reset). The standard text
  speaks of "resetting" a password, which can confuse a new user.

Firebase answers "OK" even if an address does not exist, so the page says "Firebase was **asked** to send an e-mail".
**Send the e-mail again** is on the page after creating. Later, use the Firebase Console (Users → ⋮ → Reset password).

**Waiting time:** the server asks Firebase at most once in **60 seconds** for each user, counted from the last accepted
request (the one after creating counts too). Earlier requests get `429` with the number of seconds to wait. If Firebase
refused or did not answer, there is no waiting time. The times are only kept in the server's memory, so no database
change was needed: they are forgotten when the server restarts, and several server processes would each count alone.

### If something fails

Firebase and PostgreSQL cannot share one transaction, so the code cleans up itself:

| Problem | Answer | What is left |
|---|---|---|
| A value is not valid | 400 | Nothing |
| The e-mail exists in CampusConnect | 409 | Nothing new |
| The e-mail exists only in Firebase | 409. It is never linked automatically, because we cannot know who made it | Nothing new |
| Firebase does not answer | 503 | Nothing: a login that was perhaps created is deleted again |
| PostgreSQL did not save the row | 500 or 409 | Nothing: the new login is deleted again |
| PostgreSQL saved the row, but its answer was lost | 201 | A complete account. The row is found, so the login is kept |
| PostgreSQL cannot be asked whether it saved the row | 500, with a request to check the list of users | The login is **kept**, because the row may exist. Run `check-users` |
| The new login cannot be deleted either | The message says so; the UID is in the server log | A login without a `users` row. It gets `403` everywhere |
| Only the e-mail fails | 201 with `email_sent: false` | A complete account. Send the e-mail again |

Only the login made by the **same request** can be deleted: its UID is random and made up for that request.

### Comparing both systems

```powershell
.venv\Scripts\python.exe -m flask --app run.py check-users
```

It lists users without a Firebase account, Firebase accounts without a user, different e-mails, disabled accounts, and
disabled staff who still have complaints that are not closed. It only reads and never changes anything.

## 6. Changing users

**Users → Edit** opens the page of one student or staff member.

### Name, department and role

| Field | Rule |
|---|---|
| Name | Required, at most 100 characters |
| E-mail, Firebase UID, password | Cannot be changed. If a request contains them, they are ignored |
| Department | Required for staff, and it must exist. Students have none. It can only change when all complaints assigned to this person are **closed** |
| Role | Only Student → Staff and Staff → Student. Nobody can become an Admin |

A role can only change while the user is **not part of the complaint history**. The server counts:

- complaints that the user submitted,
- assignments (current and earlier ones, and complaints that the user assigned to somebody),
- complaint updates that the user wrote.

If one of them is not zero, the answer is `409` with the numbers. Otherwise a complaint could belong to a "student"
who is staff now. Student → Staff needs a department; Staff → Student clears it. The page asks before a role changes.

**One transaction:** the user's row is locked, then the rules are checked, then everything is saved together. If
something fails, nothing is saved. Submitting a complaint and assigning a complaint lock the same row, so they cannot
happen in between.

**Firebase is not involved.** The role and department exist only in PostgreSQL, and every request reads the role from
there. So the change works at once, and there are no Firebase "custom claims" that could be out of date.

### Activate and deactivate

This sets the "disabled" mark of the **existing** Firebase account (`set_account_active()` in `app/user_accounts.py`).

- **Deactivated:** the person cannot log in. Somebody who is logged in is refused with the next request (`401`),
  because the server asks Firebase every time.
- **Activated:** the same account, e-mail and password work again.
- Nothing is deleted, and nothing is written to PostgreSQL: the user, the complaints and the history stay as they are.
- A student can be deactivated although complaints exist. Staff can continue to work on them.

### Staff with assigned complaints

Before a staff member is deactivated, the page shows how many complaints that are not closed (Open, In Progress or
Resolved) are assigned to this person. The browser sends this number back, and the server compares it. If it has
changed, nothing happens (`409`) and the page shows the new number. So the warning cannot be skipped.

The complaints **stay assigned**. CampusConnect never reassigns them by itself. What the admin does:

1. Click **Show these complaints** to open the staff page.
2. Open each complaint under "Assigned now" that is not closed.
3. Choose another person and click **Reassign** (Section 3). Inactive people are not offered.

The old assignments stay in the history. The warning stays on the page until no such complaint is left.

### Admin accounts

They can only be viewed. The server refuses every change with `403`, also for the admin's own account. So the last
active admin can never be deactivated here. Use the Firebase Console if an admin account really has to change.

### If something fails

| Problem | Answer | What happened |
|---|---|---|
| A value is not valid | 400 | Nothing was changed |
| The user does not exist in PostgreSQL | 404 | Nothing was changed |
| The role or department cannot change now | 409 with the reason | Nothing was changed |
| PostgreSQL fails while saving | 500 | Nothing was changed (rollback) |
| The account already is active or inactive | 200 with `changed: false` | Nothing had to be changed |
| The user has no Firebase account | 409 | Nothing was changed. No account is created. Run `check-users` |
| Firebase does not answer | 503 "nothing was changed" | Nothing was changed |
| Firebase changed the account, but its answer was lost | 200 | The server asks Firebase again and sees that it is done |
| Firebase cannot be asked again | 503 "not known" | Unclear. Nothing is undone or repeated: reload the page to see the state |
| PostgreSQL fails while an account is activated or deactivated | 500 before, 200 after the change | All reading is done **before** Firebase is changed, and nothing is written. So nothing has to be undone |

## 6A. Departments and categories

A student chooses a **category**. It belongs to one department, and staff of that department handle the complaint.

| Action | Rule |
|---|---|
| Add a department | The category "Other" is added in the **same transaction**: both are saved or nothing. Staff are added later on the Users page; until then the page says "No staff yet", because its complaints cannot be assigned |
| Add a category | Inside one department |
| Rename | The page shows how many staff members, categories and complaints are affected, and the admin must confirm. The server checks these numbers again; if they have changed, nothing is saved (`409`) |
| Names | 1 to 100 characters. A department name exists once, a category name once per department. Capital letters and extra spaces make no difference |
| "Other" | Cannot be renamed, because the lists find it by its name and show it last |
| Delete, or move a category to another department | Not possible. Complaints must stay with staff of their own department |

**A rename also changes what old complaints show**, because a complaint stores the number of its category, not the name.
So use it to correct a name, not to give it a new meaning. For a new meaning, add a new category.

**`seed-initial-data`** only fills an **empty** database. As soon as one department exists, it changes nothing, so a
renamed department or category never comes back under its old name.

## 6B. Reports

The admin chooses a **From** and a **To** date, or leaves them empty for all complaints. The page shows five summary
cards, a table by department and a table by category. It names no students or staff.

| Number | How it is calculated |
|---|---|
| Period | The day on which a complaint was **submitted**. Both dates are included. A day starts and ends at midnight in Pakistan (`Asia/Karachi`) |
| Open, In Progress, Resolved, Closed | The status the complaint has **now**, not the one it had at the end of the period |
| Not assigned | Complaints without a current assignment. Earlier assignments do not count |
| Average time to resolve | From the submission to the **latest** change to "Resolved", in days. Only complaints that are Resolved or Closed now. A reopened complaint counts again when it has been resolved again |
| By department | All departments, also those with 0 complaints |
| By category | Only categories with at least one complaint, highest number first |

**Every complaint is counted once**, even after many reassignments: the query joins only the current assignment and counts
different complaint numbers (`COUNT(DISTINCT ...)`). The summary and both tables are added up from the same query result,
so they always fit together. Nothing is stored: the numbers are calculated again each time.

## 7. Who may do what

| | Student | Staff | Admin |
|---|---|---|---|
| Submit a complaint | Yes | No | No |
| Read complaints | Own | Assigned to them | All |
| Change a status, write a note | No | Assigned to them | **No** |
| Assign and reassign | No | No | **Yes** |
| Edit staff name and department | No | No | **Yes** |
| See the list of all users | No | No | **Yes** |
| Create student and staff users | No | No | **Yes** |
| Change a role between Student and Staff | No | No | **Yes** |
| Activate and deactivate students and staff | No | No | **Yes** |
| Add and rename departments and categories | No | No | **Yes** |
| See the reports | No | No | **Yes** |
| Create or change an admin | No | No | No |
| Delete complaints, assignments, history, users, departments or categories | No | No | No |

How it is protected:

- `require_logged_in_admin()` runs before **every** Admin API request. It checks the Firebase token and then reads
  the role from PostgreSQL. A role sent by the browser or written in the token is ignored.
- No login → `401`. Any other role, or no CampusConnect account → `403`. Firebase cannot be reached → `503`.
- The only writing endpoints are "assign", "edit staff", "create user", "edit user", "activate or deactivate", "send the
  password e-mail", and adding and renaming departments and categories. A test fails if somebody adds another one by
  accident.
- The server finds the user to change by the number in the address and reads the role and UID from PostgreSQL. A role,
  UID or e-mail sent by the browser is never trusted.
- The password e-mail always goes to the address in the database, never to one sent by the browser, and not to admins.
- The HTML pages contain no data. They are filled from the API after the login check.
- Text from users is always shown as text, never as HTML, so scripts in a complaint cannot run.

## 8. API (`app/routes/admin.py`, `admin_users.py`, `admin_departments.py` and `admin_reports.py`)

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
| `GET /api/admin/users` | `{ users, total }`. Each user has `id`, `full_name`, `email`, `role`, `department`, `account` and `created_at`; the Firebase UID is not sent |
| `POST /api/admin/users` | Body `{ "full_name", "email", "role", "department_id" }` (the last one only for staff) → `201 { user, email_sent }` |
| `GET /api/admin/users/<id>` | `{ user }`: as in the list, plus `department_id` and `editable`. For students and staff also `departments`, `role_locked` (the reason, or null) and `open_assignments` |
| `PATCH /api/admin/users/<id>` | Body `{ "full_name", "role", "department_id" }` → `{ user }`. Send the role only to change it, and the department only for staff |
| `PUT /api/admin/users/<id>/account` | Body `{ "active": true }` or `{ "active": false, "open_assignments": 2 }` (the number only for staff) → `{ user, changed }` |
| `POST /api/admin/users/<id>/password-email` | No body → `{ email_sent: true }`, `404`, `429` with `retry_after` (seconds) if it is too soon, or `503` if it could not be sent |
| `GET /api/admin/departments` | `{ departments }`. Each one has `id`, `name`, `staff`, `complaints` and `categories` (`id`, `name`, `complaints`, `can_rename`) |
| `POST /api/admin/departments` | Body `{ "name" }` → `201 { department }` |
| `PATCH /api/admin/departments/<id>` | Body `{ "name", "confirmed": { "staff": 1, "categories": 4, "complaints": 2 } }` → `{ department }`, or `409` with the right numbers in `affected` |
| `POST /api/admin/departments/<id>/categories` | Body `{ "name" }` → `201 { category }` |
| `PATCH /api/admin/categories/<id>` | Body `{ "name", "confirmed": { "complaints": 2 } }` → `{ category }`, or `409` as above |
| `GET /api/admin/reports` | `{ summary, departments, categories }`. `summary` has `total`, `by_status`, `unassigned`, `average_days` (or null) and `resolved` (how many complaints the average is based on) |

Filters of the complaint list: `?q=` `department=<id>` `category=<id>` `status=<name>` `assigned=yes|no`
`sort=newest|oldest|updated`. Filters of the user list: `?q=` `role=Student|Staff|Admin` `department=<id>`. Dates of
the report: `?from=2026-12-01` `to=2026-12-20`. A filter or date that is not valid gets `400`.

Errors are always `{ "error": "..." }`. The edit forms also get `errors` for each field, and `409` when the role or
department cannot change now. A database error is written to the server log; the browser only gets a general message.

## 9. Files

| File | Purpose |
|---|---|
| `app/routes/admin.py` | Admin pages and Admin API |
| `app/routes/admin_users.py` | User list, creating and changing users. It uses the blueprints of `admin.py`, so the same login and role check protects it |
| `app/routes/admin_departments.py` | Departments and categories. It also uses the blueprints of `admin.py` |
| `app/routes/admin_reports.py` | The report. It only reads data and also uses the blueprints of `admin.py` |
| `app/assign.py` | `assign_complaint()`: the only place that writes assignments. Also counts open assignments and checks the department rule |
| `app/user_accounts.py` | Creates an account in Firebase and PostgreSQL, activates and deactivates it, password e-mail, command `check-users` |
| `app/firebase_auth.py` | `inactive_firebase_uids()`: which accounts are disabled or deleted |
| `app/templates/admin_*.html` | Layout and pages |
| `app/static/js/admin-common.js` | Login check, API requests, shared helpers |
| `app/static/js/admin-*.js` | One script per page |
| `app/static/css/admin.css` | Tables and the small forms of the Departments page, date fields of the Reports page; everything else comes from `student.css` |
| `tests/test_admin_*.py` | Tests |

## 10. Testing

### Automated tests

They use a temporary database and a simulated login, so they never touch real data or real Firebase.

```powershell
.venv\Scripts\python.exe -m pytest
```

Only the Admin Module:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_admin_api.py tests/test_admin_pages.py tests/test_admin_complaints.py tests/test_admin_staff.py tests/test_admin_users.py tests/test_admin_departments.py tests/test_admin_reports.py tests/test_admin_user_creation.py tests/test_admin_user_edit.py tests/test_admin_user_account.py
```

### By hand

You need one account of each role (Section 1).

1. Log in as the student and submit a complaint.
2. Log in as the admin. The dashboard says that a complaint is not assigned.
3. Find it with the search, open it and assign it.
4. Log in as that staff member: the complaint is on the dashboard.
5. As the student or the staff member, open `/admin/`. It must say "Only administrators can use this page."

Creating a real user: [user-creation-test-plan.md](user-creation-test-plan.md). Changing users, roles and accounts:
[user-management-test-plan.md](user-management-test-plan.md).

Tip: one browser keeps one login per address. Use a private window for a second account.

### What has been tested (2026-12-20)

| Check | How it was tested |
|---|---|
| Access rules, search, filters, sorting, details, assignment, disabled accounts, staff editing, "nothing changed" after a refusal, user list, creating users, failures halfway, waiting time for e-mails, editing users, roles, activating and deactivating, `check-users` | **Mocked:** 367 automated tests for all modules (temporary database, simulated login and Firebase) |
| The same rules, SQL search, history and row locks | **Real PostgreSQL**, 31 checks, in a transaction that was rolled back; simulated login |
| Finding out whether an account is active | **Real Firebase**, read-only, with the two accounts of that time. Later also with an account that was really disabled (see the last rows) |
| All admin pages, filters, assigning, error messages, expired login, logout, mobile layout | Browser, with a temporary database and a **stand-in** for Google's Firebase library |
| Real admin login, dashboard, search, filters, details, staff pages, refused requests, Student and Staff pages refused | **Real Firebase account and the real database** |
| Real logout: back to the login page; afterwards all admin pages lead to the login page and all admin API requests get `401` | **Real Firebase account and the real database** |
| Assign and reassign by the real admin to the real staff member; the history names the admin; the previous person loses access | **Real PostgreSQL**, 12 checks with a temporary complaint, rolled back; simulated login. No permanent assignment was made from the admin page yet |
| User list: access rules, search, filters, account status | **Real PostgreSQL** (read-only connection) and **real Firebase** account status with the three existing accounts; simulated login |
| Users page: filters, address bar, error messages, other roles, logged out, mobile layout | Browser, with a temporary database and a **stand-in** for Google's Firebase library. |
| Users page: the list, search, filters alone and combined, account status, writing requests refused | **Real Firebase admin login and the real database.** "Inactive" was seen later, while the real test account was deactivated |
| Creating users: unique e-mail, role and department rules, cleaning up after a refused row, keeping the login of a saved row | **Real PostgreSQL**, 11 checks, rolled back; **simulated** login and Firebase |
| Create user page: messages, cancel, double click, failed e-mail, waiting time, other roles, mobile layout | Browser, with a temporary database and a **simulated** Firebase |
| `check-users` | **Real Firebase and real PostgreSQL**, read-only: 5 users in both, all match (last run on 2026-12-20) |
| Creating a **real** student account without a password, the e-mail from Firebase, choosing a password, the first login | **Real Firebase and the real database**, one account, done by hand on 2026-12-20 |
| Editing users and changing roles: real CHECK rules, history counts, row locks, a failure while saving | **Real PostgreSQL**, 11 checks, rolled back; **simulated** login |
| Activating and deactivating: the warning, nothing written, reassigning afterwards, a Firebase failure | **Real PostgreSQL**, 10 checks, rolled back; **simulated** login and Firebase |
| What is sent to Firebase when an account is activated or deactivated | The real Firebase SDK **offline** against a fake server: only the UID and the "disabled" mark |
| User page: editing, questions, cancel, double click, changed number of complaints, failures, other roles, deactivated person, mobile layout | Browser, with a temporary database and a **simulated** Firebase |
| Changing a **real** user: the name, the role (Student → Staff → Student), deactivating and activating, with real logins and refused pages | **Passed. Real Firebase and the real database**, one student account, 2026-12-20. Everything was changed back. Results: [user-management-test-plan.md](user-management-test-plan.md#results-2026-12-20) |
| Looking at real accounts: admin view-only, locked role, warning with the number of complaints, **Cancel** | **Passed. Real Firebase and the real database**, 2026-12-20. Nothing was changed |
| Creating a real **staff** account; deactivating a staff member who has assigned complaints | **Passed. Real Firebase and the real database**, 2026-12-20, one new account and one existing staff member. The new person chose a password and logged in. The deactivated person kept the assigned complaint (1, Resolved), was not offered for assignment, and was offered again after activating; nothing was written to PostgreSQL. Not tried: a login with the deactivated staff account, and reassigning its complaint |
| Departments and categories: rules, numbers, one transaction, `seed-initial-data` after a rename | Temporary SQLite database, simulated login. On the **real PostgreSQL** database, one category without complaints was renamed and changed back (2026-12-20); only its name changed. Adding, renaming a department, and renaming a category that has complaints were **not tested there yet** |
| Departments page: forms, questions, cancel, double click, changed numbers, server error, other roles, mobile layout | Browser, with a temporary database and a **stand-in** for Google's Firebase library |
| Reports: numbers, several earlier assignments, reopened complaints, average, midnight in Pakistan, dates that are not valid | Temporary SQLite database, simulated login. The numbers and dates were also checked on the **real PostgreSQL** database (read-only, 2026-12-20, 2 complaints) and were correct; reassigned and reopened complaints were not among them |
| Reports page: dates, address bar, error messages, empty period, mobile layout | Browser, with a temporary database and a **stand-in** for Google's Firebase library. The dates, the address bar, the message for dates in the wrong order and an empty period were also checked with the **real admin login and the real database** (2026-12-20) |

## 11. Limits

- The report shows the status of today. It cannot show how many complaints were open on an earlier day.
- The average time to resolve counts all hours, also nights, weekends and holidays.
- Who renamed a department or category, and the old name, is only in the server log.
- The complaint list and the user list are not divided into pages. This is fine for a university project, not for many thousands of rows.
- If two admins reassign the same complaint one after the other, the last one counts. Both are in the history.
- If the connection breaks while PostgreSQL is still saving a new user, the check for the row could come a moment too
  early and the login would be deleted. This is very unlikely, and `check-users` shows it.
- If a complaint is assigned to a staff member in the same second in which the account is deactivated, it can still end up
  with that person. Nothing is lost: the user page and `check-users` show it, and it can be reassigned.
- Who deactivated an account and when is only in the server log, not in the database. That would need a new table.
- If two admins edit the same user one after the other, the last one counts. An old page cannot change the role back,
  because the role is only sent when the admin has changed it.
- There are no notifications: staff see new complaints when they open their dashboard.
