# Student Module – Integration Handoff

| | |
|---|---|
| **Module** | Student Module (Member 2) |
| **Branch** | `feature/student-module` |
| **Document date** | 2026-12-19 (first version 2026-11-23) |
| **Current mode** | Real mode: `USE_SAMPLE_DATA = False` since 2026-12-19 (Firebase login and PostgreSQL data) |
| **Student API** | Implemented in `app/routes/student.py` and protected by Firebase token verification (`app/firebase_auth.py`, Part F). The pages send the token and are protected by the login. |
| **Audience** | Member 1 (database), Member 3 (authentication / staff), Member 2 (student module) |

This document has these parts:

- **Part A – Confirmed existing implementation:** what is already built and tested on this branch.
- **Part B – API contract:** the agreed contract between the student pages and the backend. **Implemented.**
- **Part C – Decisions:** the decisions recorded on 2026-11-26 (C0), and the original questions.
- **Part D – Security requirements**, **Part E – Integration testing checklist**.
- **Part F – Firebase authentication:** how logins are verified, the configuration, and what is still to do.
- **Part G – Set up, run and test:** commands, student permissions, database relationships, and the manual steps.

> **Status (2026-12-19):** the Student Module is built: login, logout, protected pages, dashboard, submit form,
> My Complaints, complaint details and the API. See G6 for what has been tested and how.
> A real Firebase login was verified by the server on 2026-12-19, and the pages now use real data
> (`USE_SAMPLE_DATA = False`).

---

## Part A – Confirmed existing implementation

Everything in Part A exists on the `feature/student-module` branch and has been tested (see A7).

### A1. Files owned by Member 2

All Student Module files are **new** and start with `student`, so they do not collide with other members' files.

| File | Purpose |
|---|---|
| `app/routes/student.py` | Blueprint `student_bp` (URL prefix `/student`): the 4 HTML pages and the `USE_SAMPLE_DATA` switch. Blueprint `student_api_bp` (URL prefix `/api/student`): the 5 API endpoints and the authentication hook `get_verified_firebase_uid()`. |
| `app/templates/student_base.html` | Shared layout: header, navigation, preview banner, footer, script loading |
| `app/templates/student_dashboard.html` | Dashboard page |
| `app/templates/student_complaints.html` | My Complaints page (search and filters) |
| `app/templates/student_submit_complaint.html` | Submit Complaint form |
| `app/templates/student_complaint_detail.html` | Complaint Details page |
| `app/static/css/student.css` | Styles for all student pages (responsive) |
| `app/static/js/student-sample-data.js` | **Sample data only.** Loaded only in preview mode. |
| `app/static/js/student-common.js` | Data layer (sample or real API), login check and logout, the API contract comment, safe UI helpers, mobile menu |
| `app/static/js/student-validation.js` | Complaint form validation rules |
| `app/static/js/student-dashboard.js` | Dashboard page logic |
| `app/static/js/student-complaints.js` | My Complaints logic: search, filters, sorting |
| `app/static/js/student-submit-complaint.js` | Submit form logic |
| `app/static/js/student-complaint-detail.js` | Details page logic |
| `tests/test_student_pages.py` | Automated tests for the student pages |
| `tests/test_student_api.py` | Automated tests for the Student API (no PostgreSQL or Firebase needed) |
| `tests/sqlite_test_database.py` | Test-only helper: builds the 7 tables in a temporary in-memory SQLite database |
| `docs/student-module-integration.md` | This document |

**Change to a shared file:** `app/__init__.py` imports `student_bp` and `student_api_bp` and registers both
with `app.register_blueprint(...)`.

**Login files (Member 3), used by the Student pages:** `app/firebase_auth.py`, `app/static/js/auth.js`,
`firebase-init.js`, `login.js`, `app/templates/login.html`, `app/static/css/style.css`, `app/routes/pages.py`.

> `.claude/launch.json` exists locally only to start the dev server in a preview tool. It is **not** part of the module and should not be committed.

### A2. The four student pages and their routes

| Page | URL | Flask endpoint | Template | Page script |
|---|---|---|---|---|
| Student Dashboard | `/student/` | `student.dashboard` | `student_dashboard.html` | `student-dashboard.js` |
| My Complaints | `/student/complaints` | `student.my_complaints` | `student_complaints.html` | `student-complaints.js` |
| Submit Complaint | `/student/complaints/new` | `student.submit_complaint` | `student_submit_complaint.html` | `student-submit-complaint.js` |
| Complaint Details | `/student/complaints/<int:complaint_id>` | `student.complaint_detail` | `student_complaint_detail.html` | `student-complaint-detail.js` |

Notes:
- The routes only return HTML. All data is loaded afterwards by JavaScript through the data layer (A4).
- `<int:complaint_id>` accepts whole numbers only. `/student/complaints/abc` returns 404 automatically.
- My Complaints reads and writes its filters in the address bar: `?q=`, `?status=`, `?category=`, `?sort=` (`newest`, `oldest` or `updated`). The status cards on the dashboard link to e.g. `/student/complaints?status=Open`.
- The HTML contains no personal data. In real mode the content stays hidden until the login is confirmed (A4, T3).
- Every page and API answer is sent with `Cache-Control: no-store`.

### A3. Preview mode (sample data)

- Controlled by `USE_SAMPLE_DATA` in `app/routes/student.py`. **It is `False` (real mode) since 2026-12-19.** Set it to `True` only to preview the pages without a login.
- When it is `True`:
  - `<body data-use-sample-data="true">` is set, and a yellow **"Preview mode: … sample data …"** banner appears on every page.
  - `student-sample-data.js` is loaded. It contains 6 sample complaints with update history, plus sample categories, departments and statuses. The file header says "SAMPLE DATA - FOR FRONTEND PREVIEW ONLY".
  - Complaints "submitted" in preview mode are **not** saved to the database. They are kept only in the browser tab's `sessionStorage` (key `campusconnect.preview.submittedComplaints`) and disappear when the tab closes. The success message says so.
- When it is `False`:
  - The sample file is **not** loaded, no banner is shown, and every page needs a login and calls the real API (Part B).
  - There is **no fallback** to sample data: if the login, server or database fails, the page shows an error.
- The category and department names in the sample file are placeholders. They are not a database proposal.

### A4. Frontend data layer (`student-common.js`)

Every page gets its data through the `StudentApp` object, never directly from the sample file:

| Function | Preview mode | Real mode (`USE_SAMPLE_DATA = False`) |
|---|---|---|
| (login check, before anything else) | not needed | `GET /api/student/me` |
| `StudentApp.getComplaints()` | sample list + tab submissions | `GET /api/student/complaints` |
| `StudentApp.getComplaint(id)` | finds one in the list, or `null` | `GET /api/student/complaints/<id>`. **A 404 becomes `null`** and the page shows "Complaint not found". |
| `StudentApp.getFormOptions()` | sample categories, departments and statuses | `GET /api/student/complaint-options` |
| `StudentApp.submitComplaint(data)` | saves to `sessionStorage` | `POST /api/student/complaints` |

How real mode works:
- **Login check.** `<body data-auth="checking">` hides the content. `startSession()` asks `GET /api/student/me`:
  - `200`: the name is shown (header and "Welcome back, ...") and the page appears;
  - nobody logged in, or `401`: go to `/login?next=<this page>` (with `reason=expired` if a login ended);
  - `403`: the server's message and a **Log out** button;
  - `503`: "Service not available" and **Try again** (the server cannot reach Firebase);
  - no connection or `500`: "Something went wrong" and **Try again**.
- **Every request** sends `Authorization: Bearer <token>` with a current token from `auth.js` (`authHeaders()`).
  On `401` the token is renewed and the request is sent once more. Tokens are never stored or logged by our code.
- **Logout** signs out of Firebase and opens `/login`. Logging out in one tab also closes the pages in other tabs.
- Any other non-2xx response throws `StudentApp.ApiError` (`status` and JSON `body`).
- **Submit form:** `400` messages appear next to the fields. If the login ended, the page stays open so the typed text
  is not lost. If no answer arrived, the student is told to look in My Complaints before submitting again.
- Leaving or logging out with an unsent complaint asks for confirmation first.

### A5. Client-side validation (`student-validation.js`)

The submit form is checked in the browser before sending. **These checks can be bypassed, so the server must repeat them** (see D3).

| Field sent | Cleaning | Rules | Messages |
|---|---|---|---|
| `title` | trims the ends and collapses repeated spaces into one | required; 5–100 characters; must contain at least one letter (any language) | "Please enter a title for your complaint." / "The title must be at least 5 characters." / "The title must be 100 characters or fewer." / "The title must contain words, not only numbers or symbols." |
| `category_id` | converted to a positive whole number | required; must be one of the ids from `complaint-options` | "Please choose a category." / "Please choose a valid category from the list." |
| `description` | trims the ends; keeps line breaks | required; 20–1000 characters; must contain at least one letter | "Please describe the problem." / "Please give more detail (at least 20 characters)." / "The description must be 1000 characters or fewer." / "The description must contain words, not only numbers or symbols." |

The **Department** dropdown only shortens the category list. It is optional and is **not sent**: each category belongs
to one department, so the department follows from the category. With "All departments", categories are shown as
`Name (Department)`, e.g. `Other (Hostel Management)`. The server repeats all rules with the same messages (B6).

Other form behaviour:
- `maxlength` is 100 on title and 1000 on description.
- Character counters, inline errors and an error summary with links to the fields.
- Fields are marked with `aria-invalid`.
- The Submit button is disabled while sending, which prevents double submission.

The 100 / 1000 limits match the database (`title VARCHAR(100)`) and the server checks.

### A6. Frontend assumptions that the backend must respect or that may need changing

These are facts about the current frontend code, not database decisions.

1. **The status names are fixed in the frontend:** `STATUS_ORDER = ["Open", "In Progress", "Resolved", "Closed"]`. The status counts, badge colours (CSS classes `badge-open`, `badge-in-progress`, `badge-resolved`, `badge-closed`) and the progress tracker depend on these exact names. Any other name shows a grey badge and no current step in the tracker.
2. **The dashboard reads `updates` from the list response.** Its "Latest updates" box uses `complaints[].updates`. If the list endpoint does not include `updates`, the dashboard code must change (decision T5).
3. **Search looks inside `description`**, so the list response must include `description`.
4. **The category filter matches by `category_id`** (`?category=<id>` in the address bar), because category names are not unique (every department has an "Other").
5. **Dates are sorted as text** (string comparison). The API therefore sends every date in one format: UTC ISO 8601, e.g. `2026-11-26T08:15:00Z`. The sample data uses the same format.
6. **All values are displayed as plain text** using `textContent`, never as HTML. User text such as `<script>` is shown, not run.
7. `401` and `403` are handled on every page (A4).

### A7. Tests that exist and pass

All tests run without PostgreSQL and without real Firebase (an in-memory SQLite database and a mocked Firebase).

| File | Tests | Covers |
|---|---|---|
| `test_student_pages.py` | 17 | Pages, navigation, sample data kept separate, content hidden until the login is checked, no secrets in pages, no broken links |
| `test_student_api.py` | 33 | 401/403, ownership (another student's complaint is 404), JSON format, every validation rule, rollback, unusual numbers and text, no editing or deleting, duplicate and foreign-key rules |
| `test_firebase_auth.py` | 29 | Starting the Admin SDK, every header and token error, no connection to Firebase, the whole chain through the API, finding disabled accounts |
| `test_login_page.py` | 14 | Login form, no role choice, only public values in the page, safe `?next=`, no console output |
| `test_errors_and_headers.py` | 11 | Error pages, JSON errors, security headers, settings without debug mode |
| `test_seed_statuses.py`, `test_seed_initial_data.py` | 9 + 11 | Seed commands |

How to run: G4. What was checked by hand, and how: G6.

---

## Part B – API contract (agreed and implemented)

> Agreed on 2026-11-26 (decisions in C0) and implemented in `app/routes/student.py`.
> The field names describe the **JSON the pages read**. They are not database column names; the database source of each field is listed in B3 and B4.

### B1. Endpoints

| # | Method and path | Used by | Purpose |
|---|---|---|---|
| 0 | `GET /api/student/me` | Every page | Name and e-mail of the logged-in student: `{"student": {"full_name", "email"}}` |
| 1 | `GET /api/student/complaints` | Dashboard, My Complaints | All complaints of the **logged-in student only**, newest first |
| 2 | `GET /api/student/complaints/<id>` | Complaint Details | One complaint with its update history |
| 3 | `GET /api/student/complaint-options` | Submit form, My Complaints filters | Lists for the dropdowns |
| 4 | `POST /api/student/complaints` | Submit form | Create a complaint for the logged-in student |

Every request needs a logged-in student (Part F). Every response is JSON.
Search, filtering and sorting stay **in the browser**; the list endpoint has no query parameters.

### B2. Request and response formats

**1. `GET /api/student/complaints`**

```json
200 OK
{ "complaints": [ <Complaint>, <Complaint>, ... ] }
```
- Only the logged-in student's complaints (filtered in the database query).
- An empty list is `{"complaints": []}`, not an error.
- Each item includes `description` and `updates` (the dashboard's "Latest updates" box needs them).

**2. `GET /api/student/complaints/<id>`**

```json
200 OK
{ "complaint": <Complaint> }
```
- `404 {"error": "Complaint not found."}` if the complaint does not exist **or belongs to another student**.
  Both cases return exactly the same answer, so students cannot discover other complaint numbers.

**3. `GET /api/student/complaint-options`**

```json
200 OK
{
  "categories": [ { "id": 21, "name": "Other", "department_id": 5, "department": "Hostel Management" }, ... ],
  "statuses":   [ "Open", "In Progress", "Resolved", "Closed" ]
}
```
- Categories are grouped by department name; "Other" is last in each department.
- Category names are **not** unique (each department has an "Other"), so the pages identify a category by
  `id` and show it as `Name (Department)`.
- `statuses` come from the `statuses` table in `sort_order` (workflow order).
- There is no `departments` list any more: the department follows from the category.

**4. `POST /api/student/complaints`**

Request body (JSON):
```json
{ "title": "<text>", "category_id": <whole number>, "description": "<text>" }
```
- Any other keys (a student id, a status, a department id, ...) are **ignored**. The owner is always the
  logged-in student, the status is always Open, and the department comes from the category.
- In **one transaction** the server saves the complaint (status Open) **and** its first update:
  note `Complaint submitted.`, old status none, new status Open, author = the student.
  If either insert fails, both are rolled back.

Success:
```json
201 Created
{ "complaint": <Complaint> }
```

Validation failure:
```json
400 Bad Request
{ "errors": { "title": "<message>", "category_id": "<message>", "description": "<message>" } }
```
- Only the fields that failed are included, with the same messages as the browser checks (A5).
- A body that is not a JSON object: `400 {"error": "The request body must be a JSON object."}`.

### B3. `Complaint` object

| JSON field | Type | Database source |
|---|---|---|
| `id` | whole number | `complaints.id` |
| `title` | text | `complaints.title` |
| `description` | text | `complaints.description` |
| `category_id` | whole number | `complaints.category_id` |
| `category` | text | `categories.name` |
| `department` | text | `departments.name`, through the category |
| `status` | text | `statuses.name` of `complaints.status_id` (the current status) |
| `assigned_to` | text or `null` | `users.full_name` of the **current** assignment (`assignments.unassigned_at IS NULL`); `null` if none |
| `created_at` | UTC date/time | `complaints.created_at` |
| `updated_at` | UTC date/time | `complaints.updated_at` |
| `updates` | list of `Update` | `complaint_updates` of this complaint, oldest first (the Details page shows newest first) |

### B4. `Update` object

| JSON field | Type | Database source |
|---|---|---|
| `id` | whole number | `complaint_updates.id` |
| `created_at` | UTC date/time | `complaint_updates.created_at` |
| `author_name` | text | `users.full_name` of the author |
| `author_role` | text | `users.role` of the author (`Student`, `Staff`, `Admin`) |
| `note` | text or `null` | `complaint_updates.note` |
| `old_status` / `new_status` | status name or `null` | `statuses.name` of `old_status_id` / `new_status_id` |

The schema has no internal (staff-only) notes, so every update of a student's own complaint is visible to them.
E-mail addresses, Firebase uids and student ids are **never** sent.

**Dates:** every date is UTC ISO 8601 without fractions, e.g. `"2026-11-26T08:15:00Z"`, so the pages can sort
dates as text.

### B5. HTTP status codes

| Code | When | Body |
|---|---|---|
| 200 | Successful read | the data |
| 201 | Complaint created | `{"complaint": ...}` |
| 400 | Validation failed | `{"errors": {...}}` or `{"error": "..."}` |
| 401 | Not logged in (no, invalid or expired Firebase token). Also sends `WWW-Authenticate: Bearer`. | `{"error": "Please log in to continue."}` |
| 403 | Logged in, but no `users` row for this Firebase account | `{"error": "Your account is not registered in CampusConnect."}` |
| 403 | Logged in, but the role is not `Student` | `{"error": "Only students can use this page."}` |
| 404 | Complaint not found or not owned | `{"error": "Complaint not found."}` |
| 500 | Database error (rolled back; details only in the server log) | `{"error": "Sorry, something went wrong. Please try again later."}` |
| 500 | The `Open` status is missing (run `seed-statuses`) | `{"error": "Sorry, complaints cannot be submitted right now."}` |
| 503 | Firebase cannot be reached, so the login could not be checked. Nothing was saved. | `{"error": "The login service cannot be reached right now, ..."}` |

### B6. Server-side validation

`validate_new_complaint()` in `app/routes/student.py` repeats every A5 rule: the same cleaning, the same
5–100 / 20–1000 limits, the "must contain a letter" rule, and `category_id` must exist in `categories`.
The database CHECK rules (`ck_complaints_title_min_length`, `ck_complaints_description_min_length`) are a
second safety net.

### B7. Firebase authentication requirements

Built on the server side (Part F). In short:
1. The browser sends `Authorization: Bearer <Firebase ID token>` on every API request (`authHeaders()`).
2. The server verifies the token with the Firebase Admin SDK and returns its `uid` from
   `get_verified_firebase_uid()`.
3. The API finds the `users` row by `users.firebase_uid` and allows only `role = 'Student'`.
4. Still open: who creates the `users` row for a new student (O4 in the schema design).

---

## Part C – Decisions

### C0. Decisions recorded on 2026-11-26

| Topic | Decision |
|---|---|
| Authentication | No fake login. One isolated hook (`get_verified_firebase_uid()`) verifies the Firebase token (Part F); without a valid token the answer is 401. Student ids from the browser are never trusted. |
| API location (T1) | The Student API stays in `app/routes/student.py` (blueprint `student_api_bp`). No separate complaints blueprint. |
| Department (M2, M3) | The department follows from the category. `department_id` is not sent. (2026-12-19: an optional Department dropdown was added that only shortens the category list.) |
| Categories | Identified by `category_id`; shown as `Name (Department)`. Responses include `category_id`, `category` and `department`. |
| Dates (M8) | UTC ISO 8601, e.g. `2026-11-26T08:15:00Z`. |
| Staff names (S1) | Students may see the assigned staff member's full name. Update authors are shown by full name and role. |
| First update (M13) | Yes: `Complaint submitted.`, old status none, new status Open, author = the student, in the same transaction as the complaint. |
| Search and filters (T5) | Stay in the browser. The list endpoint includes `updates`. No server-side query parameters. |
| Status names (M5) | Open, In Progress, Resolved, Closed (seeded and CHECK-enforced). |
| Internal notes (M11, S2) | The schema has no internal notes. |
| Page protection (T3), 2026-12-19 | In the browser: the content is hidden until `GET /api/student/me` accepts the login; otherwise `/login`. No cookies, so no CSRF risk (D7). The API is the real protection. |
| After login (T4), 2026-12-19 | Students go to the page they wanted (`?next=`, only `/student/...` of this site) or to `/student/`. Staff go to `/staff/` since the Staff Module was added (see `docs/staff-module.md`), and admins to `/admin/` since the Admin Module was added (see `docs/admin-module.md`). |

The tables below are the **original** questions (2026-11-23). Their answers are in C0 and in `database/schema-design.md`.

> C1–C4 are kept as a record of what was asked and describe the code of 2026-11-23, not today's. Where they differ from C0, C0 is correct.
> Still open: S4 (students replying, editing or withdrawing) and who creates `users` rows (second half of M6, decision O4).

### C1. For Member 1 (database)

| ID | Question | Why the Student Module needs the answer | Affects |
|---|---|---|---|
| M1 | What are the final columns and keys of the 7 tables? | Every API field in B3/B4 must be mapped to the database (C4). | Backend API, worksheet C4 |
| M2 | How is a complaint connected to a **department**? | The pages show `department`, and the form currently asks for it. | `department` field, submit form |
| M3 | Does each **category** belong to one department? If so, should the student still choose a department? | If the department follows from the category, the department dropdown should be removed (a frontend change by Member 2). | Submit form, `complaint-options` |
| M4 | How is the **current status** stored, and how is **"last updated"** found (its own column, or the latest update's time)? | Needed for `status` and `updated_at`. | B3 |
| M5 | What are the exact **status names and their order**? Can they be the four in A6? | The frontend has the four names fixed. A different name breaks badges and the tracker. | `STATUS_ORDER`, CSS, `complaint-options` |
| M6 | How is a **user linked to their Firebase account**, and how are **roles** (Student / Staff / Admin) stored? Who creates the `users` row on first login? | Needed for login, ownership and the role check (B7). | All API endpoints |
| M7 | What are the **maximum lengths** of a complaint title and description in the database? | The form uses 100 / 1000. They must not exceed the database. | `student-validation.js`, form `maxlength` |
| M8 | Which **date/time type and timezone** will be stored, and in what format will the API send dates? | The pages sort dates as text, so one consistent format is required. | All dates |
| M9 | How is the **student who submitted** a complaint recorded? | Required for "my complaints" and for ownership checks (D1). | Endpoints 1, 2, 4 |
| M10 | How are **status changes** recorded in `complaint_updates` (if at all)? | The update history can show "Status changed: Old → New". | `old_status`, `new_status` |
| M11 | Can `complaint_updates` mark a note as **internal (staff-only)**? | Students must not see internal notes (D2). | Endpoints 1 and 2 |
| M12 | How do `assignments` work: one current assignment, or a history? Which one is "assigned to"? | Needed for `assigned_to`. | B3 |
| M13 | When a complaint is created, should a first "Complaint submitted" update also be created? | The sample data shows one. The real behaviour must be decided. | Update history |

### C2. For Member 3 (authentication / staff)

| ID | Question | Why it matters | Affects |
|---|---|---|---|
| F1 | Who implements Firebase token verification (`app/firebase_auth.py`), and what does it give the routes (e.g. the current user)? | The student API needs the verified current user. | All API endpoints |
| F2 | Which header and format will the browser use to send the token? | `authHeaders()` must match. | `student-common.js` |
| F3 | Which shared function will give the student pages the current Firebase ID token (e.g. from `auth.js`)? | `authHeaders()` should call it instead of duplicating Firebase code. | `student-common.js` |
| F4 | What should happen on `401` and `403`: which login page URL, and what message? | Needed for the redirect (A6 item 7). | All student pages |
| S1 | May students see the **staff member's name** in "Assigned to" and in update authors, or only a role or department? | Privacy of staff details. | `assigned_to`, `author_name` |
| S2 | Do staff write **internal notes** that students must not see? | Security requirement D2. | Endpoints 1 and 2 |
| S3 | Who may **change a complaint's status**? Only staff? | Students cannot change status in the current pages. | Confirms scope |
| S4 | Will students be allowed to **reply, edit or withdraw** a complaint later? | Not in the current Student Module requirements. It would need new pages and endpoints. | Future scope |

### C3. For the whole team (Members 1, 2 and 3)

| ID | Question | Affects |
|---|---|---|
| T1 | **Who writes the four `/api/student/...` endpoints, and in which file?** (`app/routes/complaints.py` is an existing shared placeholder. Its docstring mentions "submit, list, view, assign, and add complaint updates".) Are the paths in B1 accepted? | Backend ownership, merge conflicts |
| T2 | Who owns Firebase authentication end to end (`firebase_auth.py`, `auth.js`, `firebase-init.js`, `login.html`)? | B7 |
| T3 | How are logged-out visitors kept out of the student pages (B7 item 5)? | `student.py`, student page scripts |
| T4 | Where does a student land after login? `/student/` is proposed. | Login flow |
| T5 | Should the **list endpoint include each complaint's full `updates`**, or should the dashboard get "latest updates" another way? | `student-dashboard.js` |
| T6 | Are the JSON field names in B3/B4 accepted? Any change means a frontend change by Member 2. | All page scripts |
| T7 | Are the error formats in B2/B5 accepted? | Submit form, error handling |

### C4. Field-mapping worksheet (original version)

> **Completed on 2026-11-26:** the database source of every field is now listed in **B3** and **B4**.
> The table below is kept only as the original worksheet.

| JSON field | Planned table (from README) | Database source (column / join / calculated) | Confirmed? |
|---|---|---|---|
| `complaint.id` | `complaints` | _TBD by Member 1_ | ☐ |
| `complaint.title` | `complaints` | _TBD_ | ☐ |
| `complaint.description` | `complaints` | _TBD_ | ☐ |
| `complaint.category` | `categories` | _TBD_ | ☐ |
| `complaint.department` | `departments` | _TBD (see M2)_ | ☐ |
| `complaint.status` | `statuses` | _TBD (see M4, M5)_ | ☐ |
| `complaint.assigned_to` | `assignments`, `users` | _TBD (see M12, S1)_ | ☐ |
| `complaint.created_at` | `complaints` | _TBD (see M8)_ | ☐ |
| `complaint.updated_at` | _undecided_ | _TBD (see M4)_ | ☐ |
| (owner of the complaint – not sent) | `complaints`, `users` | _TBD (see M9)_ | ☐ |
| `update.id` | `complaint_updates` | _TBD_ | ☐ |
| `update.created_at` | `complaint_updates` | _TBD_ | ☐ |
| `update.author_name` | `users` | _TBD (see S1)_ | ☐ |
| `update.author_role` | `users` | _TBD (see M6)_ | ☐ |
| `update.note` | `complaint_updates` | _TBD_ | ☐ |
| `update.old_status` / `new_status` | `complaint_updates`, `statuses` | _TBD (see M10)_ | ☐ |
| (internal-note flag – used to filter, not sent) | `complaint_updates` | _TBD (see M11, S2)_ | ☐ |
| `categories[].id` / `name` | `categories` | _TBD_ | ☐ |
| `departments[].id` / `name` | `departments` | _TBD_ | ☐ |
| `statuses[]` | `statuses` | _TBD (see M5)_ | ☐ |

---

## Part D – Security requirements

These are requirements for whoever builds the backend. They do not depend on the final column names.

**D1. Student ownership checks (most important)**
- The student's identity must come **only from the verified Firebase token**. Never trust a student id sent in the URL, the query string or the JSON body.
- `GET /api/student/complaints` must return **only** the logged-in student's complaints. The filter must happen in the database query, not in the browser.
- `GET /api/student/complaints/<id>` must check that the complaint belongs to the logged-in student. For someone else's complaint, the proposal is to return **`404`, the same as "does not exist"**, so students cannot discover other complaint numbers. (A `403` would also be safe; the team should agree – see T7.)
- `POST /api/student/complaints` must set the owner to the logged-in student on the server.

**D2. Internal-note visibility**
- If staff can write internal notes (S2, M11), they must be **removed on the server** before any response is sent to a student. Hiding them in the browser is **not** enough: the data would still be visible in the browser's network tools.
- The same applies to any other staff-only data (e.g. staff email addresses). Only send the fields listed in B3/B4.

**D3. Server-side validation**
- Repeat all A5 rules on the server (B6). Reject unknown `category_id` / `department_id` values.
- The status of a new complaint is set by the server. The student cannot choose it.

**D4. Authentication and roles**
- Verify the Firebase token on **every** API request (B7). Reject missing, invalid or expired tokens with `401`.
- Allow only the Student role on `/api/student/...` (`403` otherwise).

**D5. Safe output**
- The student pages already display all data as plain text (A6 item 6). Any other page that shows complaint text (e.g. staff pages) must also escape it. Jinja templates do this automatically; JavaScript must use `textContent`, not `innerHTML`.

**D6. Errors and secrets**
- Never send database errors, stack traces or tokens to the browser. Log them on the server only (as `/health` already does).
- Never commit `.env`, Firebase service-account files or tokens (already covered by `.gitignore`).

**D7. If cookies are chosen for page protection (T3)**
- If the team chooses cookie-based sessions instead of (or in addition to) a token header, state-changing requests such as `POST` need CSRF protection. This does not apply if only the `Authorization` header is used.

**D8. Sample data**
- `USE_SAMPLE_DATA` must be `False` in any real deployment. The test `test_real_mode_does_not_load_sample_data` confirms the sample file is not loaded when it is `False`.

---

## Part E – Integration testing checklist

> Ticked on 2026-12-19. The API items are covered by automated tests with a **mocked** Firebase login and were repeated on
> the real PostgreSQL database in a transaction that was rolled back. The browser items were checked with a temporary
> database and a **stand-in** for Google's Firebase library.
> The main steps were then repeated with a real Firebase login and real data: see G6.

### E1. Before switching off preview mode
- [x] The schema is applied to the database, and the field mapping is written down (in B3 and B4; C4 is the original blank worksheet).
- [ ] Decisions M1–M13, F1–F4, S1–S4 and T1–T7 are answered and recorded in this document. (Open: S4, and who creates `users` rows, O4.)
- [x] Member 2 has updated the frontend for any changed field names, status names, the department question (M3) and the list `updates` question (T5).
- [x] `authHeaders()` sends the agreed token header (F2, F3).
- [x] `401` / `403` handling is added on the student pages (F4).
- [x] Page protection for logged-out visitors is in place (T3).

### E2. API tests (backend, automated where possible)
- [x] No token → `401` on every endpoint.
- [x] Invalid or expired token → `401`.
- [x] A staff or admin token → `403` on `/api/student/...`.
- [x] Student A's list contains **none** of student B's complaints.
- [x] Student A requesting student B's complaint by id → `404` (or the agreed code).
- [x] A complaint id that does not exist → `404`.
- [x] `POST` with a `student_id` (or similar) in the body → the extra value is ignored, and the owner is still the token's student.
- [x] `POST` with each A5 rule broken (empty, too short, too long, symbols only, unknown category/department) → `400` with the correct field keys.
- [x] `POST` with valid data → `201` and a `complaint` that contains `id`. The row exists in PostgreSQL with the correct owner and initial status.
- [x] Internal notes (if they exist) never appear in the responses of endpoints 1 and 2.
- [x] Dates use the agreed format (M8) in every response.
- [x] `complaint-options` returns statuses in workflow order with the agreed names.

### E3. Frontend tests with real data (`USE_SAMPLE_DATA = False`)
- [x] `python -m pytest` passes.
- [x] No yellow preview banner. `student-sample-data.js` is not requested (check the browser's Network tab).
- [x] Dashboard counts match the database for a test student.
- [x] My Complaints: search by word and by number, each status filter, the category filter and all three sort orders work.
- [x] Submit a valid complaint → it appears in My Complaints and on the dashboard, and it is in the database.
- [x] Submit an invalid complaint → messages appear next to the fields (browser checks), and server `400` messages also appear in the correct place.
- [x] Details page shows all fields, the correct tracker step and the update history (newest first).
- [x] Opening another student's complaint URL shows "Complaint not found".
- [x] Logging out, then opening `/student/`, leads to the agreed behaviour (T3).
- [x] An expired session (`401`) leads to the agreed behaviour (F4).
- [x] Mobile width (about 375 px): no sideways scrolling, and the menu button works.
- [x] No errors in the browser console.

### E4. Switching to real data (only after the real Firebase check in G5)
1. Set `USE_SAMPLE_DATA = False` in `app/routes/student.py`. **Done on 2026-12-19.**
2. Run all tests in E2 and E3.
3. Keep `student-sample-data.js` in the project for future frontend previews, or remove it as a team decision. It is never loaded in real mode.

---

## Part F – Firebase authentication

**Status (2026-11-26): the server side is built (Member 3, Phase 1).** `app/firebase_auth.py` verifies Firebase
ID tokens with the Firebase Admin SDK and is connected to the Student API.

**Status (2026-12-19): the browser side is built and the Student pages use it.** The real Firebase project exists, the web
config works, and a real login in the browser succeeded. The service-account key is
configured, and the server has verified a real token (G6).

### F1. How a request is checked

```
browser: Authorization: Bearer <Firebase ID token>
   │
   ├─ get_verified_firebase_uid()                  app/routes/student.py
   │     └─ verify_bearer_token(header)            app/firebase_auth.py
   │           header not exactly "Bearer <token>"     ──> None ──> 401
   │           Firebase not configured                  ──> None ──> 401
   │           auth.verify_id_token(token, check_revoked=True,
   │                                clock_skew_seconds=10)
   │             invalid / expired / revoked / disabled
   │             / wrong project                        ──> None ──> 401
   │             Firebase cannot be reached             ──> FirebaseUnavailable ──> 503
   │           returns the token's verified "uid"
   │
   ├─ users row WHERE firebase_uid = uid
   │     not found ─────────────────────────────────────> 403 "Your account is not registered in CampusConnect."
   │     users.role != 'Student' ───────────────────────> 403 "Only students can use this page."
   │
   └─ g.current_student = that user ──> endpoint; every query is filtered by this user
```

- The **role always comes from the `users` table**. Roles, ids or uids sent by the browser (headers, query
  string, body) and custom claims inside the token are never used.
- No `users` row is ever created automatically, and nobody is ever given Admin automatically.
- Passwords are handled by Firebase only. CampusConnect stores only `users.firebase_uid`.
- **Fail closed:** if Firebase is not configured, the app still starts, logs a warning, and refuses every
  login with 401. If Firebase is configured but cannot be reached, every request is refused with 503, because the
  login itself may be fine. Tokens and key-file contents are never written to the log.

### F2. Server configuration

| Environment variable (`.env`) | Meaning |
|---|---|
| `FIREBASE_CREDENTIALS_PATH` | Path to the Firebase **service-account key** (JSON). A relative path is read from the project root. Keep the file **outside** the project folder (or in a git-ignored folder such as `credentials/`). Never commit it. |

`config.py` reads it into `Config.FIREBASE_CREDENTIALS_PATH`, and `create_app()` calls `init_firebase(app)`.
The server needs no other variable: the Firebase project id is read from the key file, and every token is checked
against that project.

The **login page** needs four more variables. They are the *public* web-app config (F3 step 5), not secrets:

| Environment variable (`.env`) | Firebase web config key |
|---|---|
| `FIREBASE_WEB_API_KEY` | `apiKey` |
| `FIREBASE_WEB_AUTH_DOMAIN` | `authDomain` |
| `FIREBASE_WEB_PROJECT_ID` | `projectId` |
| `FIREBASE_WEB_APP_ID` | `appId` |

If any of the four is empty, `/login` says that login is not available and the form stays disabled. They must come
from the **same** Firebase project as the service-account key; otherwise the API refuses every token with 401.

#### Browser files

| File | Purpose |
|---|---|
| `app/templates/login.html` | Login page (`GET /login`). Email and password only: no sign-up, no role choice. |
| `app/static/js/firebase-init.js` | Starts the Firebase Web SDK (CDN, pinned to 13.4.0) with the public config Flask puts in the page. |
| `app/static/js/auth.js` | `login()`, `logout()`, `getIdToken()`, `onUserChanged()`, `loginErrorMessage()`. Also available to ordinary scripts as `window.CampusConnectAuth`. |
| `app/static/js/login.js` | Form checks and error messages. After login it asks `GET /api/me`; only if the server accepts the login does it open the pages for that role. |

`getIdToken()` returns a valid token (Firebase renews it automatically), or `null` if nobody is logged in.
`getIdToken(true)` forces a brand-new one. The password goes from the browser to Firebase only, never to Flask.

### F3. Firebase Console set-up (once per project)

1. **Create or open the Firebase project** at console.firebase.google.com.
2. **Authentication → Sign-in method:** enable the provider the team chooses (Email/Password is the simplest).
   Turn off providers that are not used.
3. **Authentication → Settings → Authorized domains:** keep `localhost`; add the real domain before deployment.
4. **Project settings → Service accounts → Generate new private key.** Save the JSON file outside the project
   folder and put its path in `FIREBASE_CREDENTIALS_PATH`. Treat it like a password. If it is ever shared or
   committed by mistake, delete that key in the Console and generate a new one.
5. **Project settings → General → Your apps → Web app:** register a web app. Its *public* config (apiKey,
   authDomain, projectId, appId) goes into the four `FIREBASE_WEB_*` variables (F2). It is not a secret and is
   not the service-account key.
6. **Link each person to the database:** create the person in **Authentication → Users** (or let them sign
   up), copy their **User UID**, and insert a `users` row with that `firebase_uid`, their `full_name`, `email`
   and `role` (`Student` with no department, `Staff` with a department, or `Admin`). Who does this for real
   users is still open (decision O4); until then a correctly logged-in person without a row gets 403.

### F4. What is still to do

| Who | What |
|---|---|
| Team | How `users` rows are created for new people (O4). |
| Team | Should people stay logged in after closing the browser? Firebase does this by default, which is a risk on shared lab computers. |

### F5. Tests (no real Firebase)

- `tests/test_firebase_auth.py` mocks the Firebase Admin SDK (`initialize_app`, `credentials.Certificate`,
  `auth.verify_id_token`). It covers: starting the SDK (not configured, missing file, broken file, reuse,
  relative path), every header and token error (missing, malformed, invalid, expired, revoked, disabled,
  no uid), no connection to Firebase (503 in every API), and the whole chain through the Student API (valid student, unknown uid → 403
  with no account created, Staff/Admin → 403, role claims and role headers ignored).
- `tests/test_student_api.py` replaces `get_verified_firebase_uid()` with a mock inside single tests only
  (`login_as()`), to test the endpoints themselves.
- `tests/test_login_page.py` covers `/login`: the form, no role field, the "not configured" message, only the four
  public values sent to the browser, no secrets or keys in the page or the JavaScript files.
- Login, logout and the error messages run only in a browser; see G6 for how they were checked.
- Real credentials are never loaded in tests: every test config sets `FIREBASE_CREDENTIALS_PATH = None`, and
  `tests/conftest.py` empties that variable before `config.py` is imported.

---

## Part G – Set up, run and test

### G1. How the parts fit together

```
Browser                                  Flask                              PostgreSQL
/login  ── email + password ──> Firebase (Google)
        <── ID token ────────────
/student/... page (HTML, no data) <───── student_bp
student-common.js ── Bearer token ─────> student_api_bp
                                           firebase_auth.py: token valid? ── uid
                                           users.firebase_uid = uid ────────> users (role)
                                           only this student's rows ────────> complaints, ...
        <── JSON ────────────────────────
```

### G2. Database relationships used

| From | To | Meaning |
|---|---|---|
| `users.firebase_uid` | Firebase user | Who is logged in (unique) |
| `complaints.student_id` | `users` | The owner. Every Student API query filters by it |
| `complaints.category_id` → `categories.department_id` | `departments` | The department follows from the category |
| `complaints.status_id` | `statuses` | Current status |
| `assignments.complaint_id`, `staff_id` | `complaints`, `users` | "Assigned to" = the row with no `unassigned_at` |
| `complaint_updates.complaint_id`, `author_id`, `old_status_id`, `new_status_id` | `complaints`, `users`, `statuses` | Update history |

**Students may** submit complaints, and view their own complaints, updates, status and the assigned staff member's name.
**Students may not** assign, edit or delete complaints, change a status, see another student's complaints, or use staff or
admin functions. The Student API has no endpoints for these, and Staff/Admin accounts get `403` from it.

### G3. Set up (Windows, PowerShell, from the project folder)

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `.env` (never commit it):

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | Long random text |
| `DATABASE_URL` | PostgreSQL address, user and password |
| `FLASK_APP`, `FLASK_DEBUG` | `run.py`; `0` for a demo, `1` only on your own computer while you change the code |
| `FIREBASE_CREDENTIALS_PATH` | Path to the private service-account key, **outside** this folder (F2) |
| `FIREBASE_WEB_API_KEY`, `FIREBASE_WEB_AUTH_DOMAIN`, `FIREBASE_WEB_PROJECT_ID`, `FIREBASE_WEB_APP_ID` | Public web config (F2) |

Then create the tables and the lookup data (safe to repeat):

```powershell
.venv\Scripts\python.exe -m flask --app run.py db upgrade
.venv\Scripts\python.exe -m flask --app run.py seed-statuses
.venv\Scripts\python.exe -m flask --app run.py seed-initial-data
```

### G4. Run and test

```powershell
.venv\Scripts\python.exe run.py
```

Open http://localhost:5000. Stop the server with Ctrl+C. Automated tests:

```powershell
.venv\Scripts\python.exe -m pytest
```

### G5. Manual steps that need the Google account

1. **Service-account key:** Firebase Console → Project settings → Service accounts → Generate new private key. Keep the
   file outside the project folder, put its path in `FIREBASE_CREDENTIALS_PATH`, and restart Flask. The log must say
   nothing about "Firebase is not configured".
2. **Real check:** log in at `/login`. The dashboard opens only if the server verified the real token and found the
   student in PostgreSQL. If the page says the server "could not confirm your login", check the key path and that the
   key and the `FIREBASE_WEB_*` values are from the same project.
3. `USE_SAMPLE_DATA` in `app/routes/student.py` is already `False`, so no change is needed there.
4. **New students:** create them in Authentication → Users, then add their `users` row (F3 step 6).
5. **Before going online:** add the real domain under Authentication → Settings → Authorized domains.

### G6. What has been tested, and how (2026-12-19)

| Check | How it was tested |
|---|---|
| Firebase web config, real e-mail/password login in the browser | Real Firebase project |
| Student found by uid, submit, list, details, isolation, 401/403/404 | Automated tests (mocked login), and the real PostgreSQL in a rolled-back transaction |
| Login redirect, wrong password, dashboard, form, expired login, logout, Back button, staff and unregistered accounts, server errors, mobile layout | Browser, with a temporary database and a stand-in for Google's Firebase library |
| Server verification of a real Firebase token; real dashboard, submit, My Complaints, details, logout, protected pages | Real Firebase login and the real PostgreSQL database |
| Another student gets 404 for a saved complaint | Real PostgreSQL, with a simulated second student (rolled back). Not yet tried with two real Firebase accounts |
| Wrong password, expired login, Staff/Admin accounts | Not tried with real Firebase accounts; see the rows above |

---

## Change log

| Date | Change |
|---|---|
| 2026-11-23 | First version (Member 2). Preview-mode frontend complete. API contract proposed. All database and authentication decisions open. |
| 2026-11-26 | Student API implemented (Part B). Decisions recorded (C0). Department dropdown removed; categories identified by id. Dates in UTC. Firebase hand-off added (Part F). Preview mode still on. |
| 2026-11-26 | Firebase token verification built and connected (Member 3, Phase 1). Part F rewritten: request flow, configuration, Firebase Console set-up, remaining work. |
| 2026-12-19 | Browser login built (Member 3, Phase 2): `/login`, `auth.js`, `firebase-init.js`, `login.js`, public `FIREBASE_WEB_*` settings. Not yet tested with a real Firebase project. |
| 2026-12-19 | Student pages connected to the login: token on every request, page protection (T3), redirect after login (T4), logout, student name, total card, optional Department filter, `GET /api/student/me`. Part G added. |
| 2026-12-19 | Service-account key configured. Real login, token verification, dashboard, submission, history, details and logout verified. `USE_SAMPLE_DATA` set to `False`. |
| 2026-12-19 | The login page now asks `GET /api/me` and opens the pages for the role (Staff Module, `docs/staff-module.md`). The student pages and the Student API did not change. |
