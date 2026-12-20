# CampusConnect – Database Schema Design and ER Diagram

| | |
|---|---|
| **Phase** | Database Design (Member 1) |
| **Document date** | 2026-11-24 (revision 3) |
| **Status** | **Built.** The 7 tables exist (`app/models.py`, migration `ae85c6eaeb76`) and are used by the Student and Staff Modules. |
| **Database** | PostgreSQL (through Flask-SQLAlchemy and Flask-Migrate) |

> **Note (2026-12-19):** the text below is the original design from 2026-11-24, before anything was
> built, so it still says "proposed" and "later". The decisions made since then are in
> `docs/student-module-integration.md` (C0) and `docs/staff-module.md` (Section 2).

How to read this document:

- ✅ **Confirmed** = written in the project already (README, Student Module code, or the team's own instructions).
- 🟡 **Proposed** = a design decision made in this document. It needs team approval.
- ❓ **Open** = a question this design cannot answer alone. All open questions are collected in Section 12.

---

## 1. Confirmed requirements (the facts the design is built on)

| # | Requirement | Source |
|---|---|---|
| R1 | Exactly 7 tables: `departments`, `users`, `categories`, `statuses`, `complaints`, `assignments`, `complaint_updates` | README, team instructions |
| R2 | Three roles: **Student, Staff, Admin** | README "Role-based access" |
| R3 | Every user is linked to their **Firebase account**. **Passwords are never stored** in our database. | README |
| R4 | Departments are the university offices that **handle** complaints (e.g. IT, Hostel, Examinations, Accounts) | README table descriptions |
| R5 | One department has many categories; each category belongs to **one** department | Team instructions |
| R6 | One student can submit many complaints | Team instructions |
| R7 | Each complaint belongs to **one** category | Team instructions |
| R8 | Statuses are values such as **Open, In Progress, Resolved, Closed** | README; fixed in `student-common.js` (`STATUS_ORDER`) |
| R9 | Complaints are **assigned to staff members** | README |
| R10 | Complaint updates hold **progress notes and status changes** over time | README |
| R11 | Complaint title: 5–100 characters. Description: 20–1000 characters. | Student Module form (`student-validation.js`) |
| R12 | **Frontend fact, not a requirement:** the Student Module's category filter currently compares category **names** (integration doc A6 item 4). Globally unique category names are **not** a confirmed requirement. This design recommends changing the filter to compare category **ids** during integration (see D6). | Student integration doc, A6 item 4 |
| R13 | Complaint ids are **whole numbers** (route `/student/complaints/<int:id>`) | `app/routes/student.py` |
| R14 | Dates must use **one consistent ISO 8601 format** (the pages sort dates as text) | Student integration doc, A6 item 5 |

> ⚠️ **The original design request was cut off** after "Department" in the relationships list.
> The relationships that were **not** in that request are marked 🟡 Proposed.

---

## 2. Design rules used for every table (🟡 Proposed)

| Rule | Decision | Why (simple explanation) |
|---|---|---|
| Primary key | Every table has `id`: a whole number that PostgreSQL increases automatically | Simple, fast to join, and matches R13. It is also what Flask-SQLAlchemy expects by default. |
| Foreign key names | `<thing>_id`, e.g. `category_id` | You can tell at a glance which table a column points to. |
| Dates and times | `TIMESTAMPTZ` (timestamp **with** time zone) | A `TIMESTAMPTZ` value is an exact, time-zone-aware **point in time**: the same moment is the same value wherever it was entered from. (PostgreSQL only shows it in a particular time zone when it is read; the stored moment does not change.) **API rule:** every API response must send timestamps **in UTC, in ISO 8601 format ending in `Z`**, always with the same precision (whole seconds), e.g. `2026-11-21T09:15:00Z`. One fixed format is required because the pages sort dates as text (R14). |
| Text with a known limit | `VARCHAR(n)` | The database itself rejects text that is too long. |
| Roles | A `role` column in `users` with a `CHECK` rule | There is no `roles` table in the approved 7 tables, and there are only 3 fixed roles. |
| Deleting rows | **Every foreign key uses `ON DELETE RESTRICT`.** No `CASCADE` anywhere. | A row cannot be deleted while other rows still point to it, so existing history is never deleted as a side effect. RESTRICT does **not** stop deleting a row that nothing points to. See D8. |
| Checks in the database | `NOT NULL`, `UNIQUE`, `CHECK` and foreign keys wherever possible | The database protects the data even if the Python code has a bug. |

---

## 3. Tables

Legend: **PK** = primary key, **FK** = foreign key, **UQ** = unique, **NN** = not null (required).

### 3.1 `departments`

The university offices that handle complaints (R4).

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `name` | VARCHAR(100) | NN, UQ | e.g. "IT Department" |
| `created_at` | TIMESTAMPTZ | NN, default `now()` | 🟡 When the row was added |

### 3.2 `users`

Everyone who uses the system (R2, R3). There is no password column (R3).

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `firebase_uid` | VARCHAR(128) | NN, UQ | 🟡 The Firebase account id. This is how a logged-in person is found in our database (answers M6). Firebase ids are at most 128 characters. |
| `full_name` | VARCHAR(100) | NN | Shown e.g. as an update's author |
| `email` | VARCHAR(255) | NN, unique **ignoring upper/lower case** (see below) | Copied from Firebase |
| `role` | VARCHAR(10) | NN, `CHECK (role IN ('Student','Staff','Admin'))` | R2 |
| `department_id` | INTEGER | FK → `departments.id` (RESTRICT); **required for Staff, must be empty for Student and Admin** | 🟡 The handling department a **staff** member works in |
| `created_at` | TIMESTAMPTZ | NN, default `now()` | |

🟡 Extra rules:
- **Role and department must match:**

  ```sql
  CHECK (
      (role = 'Staff' AND department_id IS NOT NULL)
      OR
      (role IN ('Student', 'Admin') AND department_id IS NULL)
  )
  ```

  Only **Staff** users belong to a handling department, because staff are the people who work on
  complaints for that office. **Students** submit complaints and do not belong to a handling department.
  **Admins** oversee the whole system rather than one office. The database therefore rejects a staff user
  without a department, and a student or admin with one.
- **Email normalisation (backend):** before saving, the Flask code stores the email **trimmed and in lower case** (`email.strip().lower()`), so `Ali@Uni.edu` and `ali@uni.edu` are saved the same way.
- **Unique index on `lower(email)`:** `CREATE UNIQUE INDEX ... ON users (lower(email))`. This is the database's safety net: even if some code forgets to lower-case an email, PostgreSQL refuses a second account whose email differs only in upper/lower case. Because this index already guarantees uniqueness, the plain `UNIQUE` on `email` is **not** needed.

> Why is `department_id` empty for students? In this project a "department" is an office that
> **handles** complaints (R4), not a student's study department. Storing a student's study
> department is not a stated requirement, so it is left out.

### 3.3 `categories`

Types of complaint that a student can choose (R5).

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `name` | VARCHAR(100) | NN | e.g. "Wi-Fi / Internet" |
| `department_id` | INTEGER | NN, FK → `departments.id` (RESTRICT) | ✅ Each category belongs to one department (R5) |

🟡 Extra rule: **`UNIQUE (department_id, name)`**. A department cannot have the same category
name twice, but two **different** departments may each have a category with the same name
(for example, "Other"). Global name uniqueness is not a requirement (R12).

> Because names can repeat across departments, screens should identify a category by its **id**,
> and a dropdown should show the department next to the name, e.g. "Other (Hostel Office)". See D6.

### 3.4 `statuses`

The possible states of a complaint (R8).

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `name` | VARCHAR(30) | NN, UQ, CHECK (see below) | Only `Open`, `In Progress`, `Resolved`, `Closed` are allowed (the frontend depends on these exact names) |
| `sort_order` | SMALLINT | NN, UQ, CHECK (see below) | 🟡 Workflow order. The Student Module needs statuses "in workflow order" for its progress tracker. |

🟡 Extra rules, enforced **by PostgreSQL itself** (not only by the Python code):

```sql
-- 1. Only the four approved names
CHECK (name IN ('Open', 'In Progress', 'Resolved', 'Closed'))

-- 2. Each name has its fixed position in the workflow
CHECK (
       (name = 'Open'        AND sort_order = 1)
    OR (name = 'In Progress' AND sort_order = 2)
    OR (name = 'Resolved'    AND sort_order = 3)
    OR (name = 'Closed'      AND sort_order = 4)
)
```

What these rules guarantee:
- **Every row that is inserted must be one of the four approved name/order pairs:**
  (`Open`, 1), (`In Progress`, 2), (`Resolved`, 3), (`Closed`, 4).
  Rule 1 rejects any other name, e.g. `'open'`, `'Pending'` or `'Done'`.
  Rule 2 rejects a correct name with the wrong position, e.g. `('Closed', 1)`.
- **No duplicates:** `UNIQUE (name)` and `UNIQUE (sort_order)` stop the same name or the same
  position from being inserted twice.
- So the table can hold **at most** these four rows, and each row is always correct.

What these rules do **not** guarantee:
- **They do not make sure that all four rows exist.** A `CHECK` rule only checks the rows that are
  inserted; it cannot complain about a row that is missing. An empty table, or a table with only
  `Open` and `Closed`, is still valid as far as the database is concerned.

What the application must therefore do:
- **During database initialisation** (the later "insert starting data" step, Section 11), the application
  must **insert all four status rows** and then **check that all four are present** (for example, count
  the rows and confirm each of the four names is found). If any is missing, initialisation should stop
  with a clear error instead of running with an incomplete status list.
- **Look statuses up by name, not by id.** The `id` values are not fixed by any rule and may differ between
  databases. The Python code should find a status **by name** (e.g. "Open"), never by a hard-coded id number
  such as `status_id = 1`.
- Adding or renaming a status later would need a migration that changes these rules, and a frontend change (R8).

Planned starting rows (to be inserted **later**, not now):

| id | name | sort_order |
|---|---|---|
| 1 | Open | 1 |
| 2 | In Progress | 2 |
| 3 | Resolved | 3 |
| 4 | Closed | 4 |

### 3.5 `complaints` (the main table)

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | R13 |
| `title` | VARCHAR(100) | NN, `CHECK (char_length(btrim(title)) >= 5)` | R11 |
| `description` | VARCHAR(1000) | NN, `CHECK (char_length(btrim(description)) >= 20)` | R11 |
| `student_id` | INTEGER | NN, FK → `users.id` (RESTRICT) | ✅ The student who submitted it (R6) |
| `category_id` | INTEGER | NN, FK → `categories.id` (RESTRICT) | ✅ One category (R7) |
| `status_id` | INTEGER | NN, FK → `statuses.id` (RESTRICT) | 🟡 The **current** status (see D2) |
| `created_at` | TIMESTAMPTZ | NN, default `now()` | |
| `updated_at` | TIMESTAMPTZ | NN, default `now()` | 🟡 Time of the latest complaint activity: progress note, status change, assignment or reassignment (D2) |

🟡 **There is no `department_id` column here, on purpose.** The department is always found
through the category: complaint → category → department. See D1.

### 3.6 `assignments`

Which staff member is responsible for which complaint (R9). 🟡 Keeps a **history**, so a
reassignment does not erase who worked on it before.

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `complaint_id` | INTEGER | NN, FK → `complaints.id` (RESTRICT) | |
| `staff_id` | INTEGER | NN, FK → `users.id` (RESTRICT) | The staff member assigned |
| `assigned_by_id` | INTEGER | FK → `users.id` (RESTRICT), **may be empty** | 🟡 Who made the assignment. **Optional** until the team decides whether every assignment must record who made it (❓ O3). |
| `assigned_at` | TIMESTAMPTZ | NN, default `now()` | |
| `unassigned_at` | TIMESTAMPTZ | may be empty | 🟡 **Empty = this is the current assignment.** Filled when the complaint is reassigned. |

🟡 Extra rules in the database:
- A **partial unique index** on `complaint_id WHERE unassigned_at IS NULL`, so a complaint can have **at most one current** assignment (answers M12).
- `CHECK (unassigned_at IS NULL OR unassigned_at >= assigned_at)`.

🟡 Extra rules in the backend (the database cannot check these, see D5):
- `staff_id` must be a user with role **Staff**.
- **The staff member's department must equal the department of the complaint's category**
  (`users.department_id = categories.department_id`, joined through `complaints.category_id`).
  For example, an IT staff member cannot be assigned a hostel complaint.
- If `assigned_by_id` is given, it must be a **Staff** or **Admin** user.

### 3.7 `complaint_updates`

The history of a complaint: progress notes and status changes (R10).

| Column | Type | Rules | Notes |
|---|---|---|---|
| `id` | INTEGER | PK | |
| `complaint_id` | INTEGER | NN, FK → `complaints.id` (RESTRICT) | |
| `author_id` | INTEGER | NN, FK → `users.id` (RESTRICT) | Who wrote it (student, staff or admin) |
| `note` | VARCHAR(1000) | may be empty (NULL), but never blank text | The message |
| `old_status_id` | INTEGER | FK → `statuses.id` (RESTRICT), may be empty | Status **before** the change |
| `new_status_id` | INTEGER | FK → `statuses.id` (RESTRICT), may be empty | Status **after** the change |
| `created_at` | TIMESTAMPTZ | NN, default `now()` | |

🟡 Extra rules:

| Rule | SQL | What it means |
|---|---|---|
| No blank notes | `CHECK (note IS NULL OR note ~ '[^[:space:]]')` | A note is either missing (NULL) or contains at least one character that is not a space, tab or line break. `''` and `'   '` are rejected. |
| Something must happen | `CHECK (note IS NOT NULL OR new_status_id IS NOT NULL)` | An update must contain a real note, a status change, or both. |
| Status change is consistent | `CHECK (old_status_id IS NULL OR (new_status_id IS NOT NULL AND old_status_id <> new_status_id))` | If an old status is given, a **different** new status must be given too. |

Together, the first two rules mean: **an empty or whitespace-only note is only acceptable when a
status change is present**, and in that case the backend stores the note as NULL (not as blank text).
The backend should convert a blank note to NULL before saving; the database rejects it if this is forgotten.

How the three kinds of update look:

| Kind | `note` | `old_status_id` | `new_status_id` |
|---|---|---|---|
| First update, created automatically on submission (D7) | "Complaint submitted." | empty | Open |
| Status change | optional | In Progress | Resolved |
| Note only | "Technician visits tomorrow." | empty | empty |

❓ **Internal (staff-only) notes are not in this design.** Whether staff can write notes that
students must not see (M11 / S2) is still open. No `is_internal` column is added until the team confirms (O1).

---

## 4. Relationships

| # | Relationship | Type | Foreign key | Status |
|---|---|---|---|---|
| 1 | A department has many categories; a category belongs to one department | 1 : N | `categories.department_id` | ✅ Confirmed (R5) |
| 2 | A student submits many complaints; a complaint has one student | 1 : N | `complaints.student_id` | ✅ Confirmed (R6) |
| 3 | A category has many complaints; a complaint has one category | 1 : N | `complaints.category_id` | ✅ Confirmed (R7) |
| 4 | A department has many staff users; a staff user belongs to one department | 1 : N (required for Staff, always empty for Student and Admin) | `users.department_id` | 🟡 Proposed |
| 5 | A status is the current status of many complaints | 1 : N | `complaints.status_id` | 🟡 Proposed |
| 6 | A complaint has many assignments over time (at most one current) | 1 : N | `assignments.complaint_id` | 🟡 Proposed |
| 7 | A staff user has many assignments | 1 : N | `assignments.staff_id` | 🟡 Proposed (supports R9) |
| 8 | A user (staff/admin) makes many assignments | 1 : N (optional) | `assignments.assigned_by_id` | 🟡 Proposed, optional (O3) |
| 9 | A complaint has many complaint updates (at least one, if D7 is approved) | 1 : N | `complaint_updates.complaint_id` | 🟡 Proposed (supports R10) |
| 10 | A user writes many complaint updates | 1 : N | `complaint_updates.author_id` | 🟡 Proposed |
| 11 | A status appears as old/new status in many updates | 1 : N (optional, twice) | `complaint_updates.old_status_id`, `new_status_id` | 🟡 Proposed (supports R10) |
| — | Complaint → department | **Derived**, no column | through `categories.department_id` | 🟡 Proposed (D1) |

**Many-to-many:** complaints and staff users are many-to-many (one staff member handles many
complaints, and a complaint can be handled by different staff over time). The
`assignments` table is the **link table** that turns this into two 1 : N relationships.

---

## 5. ER diagram

The diagram below uses Mermaid. It is drawn automatically on GitHub and in VS Code (with a Mermaid preview extension).
Crow's-foot symbols: `||` = exactly one, `|o` = zero or one, `o{` = zero or many.

```mermaid
erDiagram
    departments ||--o{ categories : "owns"
    departments |o--o{ users : "employs (staff)"
    users ||--o{ complaints : "submits (student)"
    categories ||--o{ complaints : "classifies"
    statuses ||--o{ complaints : "is current status of"
    complaints ||--o{ assignments : "has"
    users ||--o{ assignments : "is assigned (staff)"
    users |o--o{ assignments : "assigns (optional)"
    complaints ||--o{ complaint_updates : "has"
    users ||--o{ complaint_updates : "writes"
    statuses |o--o{ complaint_updates : "old / new status"

    departments {
        int id PK
        varchar name UK
        timestamptz created_at
    }
    users {
        int id PK
        varchar firebase_uid UK
        varchar full_name
        varchar email "unique on lower(email)"
        varchar role "Student, Staff or Admin"
        int department_id FK "staff only"
        timestamptz created_at
    }
    categories {
        int id PK
        varchar name "unique per department"
        int department_id FK
    }
    statuses {
        int id PK
        varchar name UK
        smallint sort_order UK
    }
    complaints {
        int id PK
        varchar title
        varchar description
        int student_id FK
        int category_id FK "department comes from here"
        int status_id FK "current status"
        timestamptz created_at
        timestamptz updated_at
    }
    assignments {
        int id PK
        int complaint_id FK
        int staff_id FK
        int assigned_by_id FK "optional"
        timestamptz assigned_at
        timestamptz unassigned_at "empty = current"
    }
    complaint_updates {
        int id PK
        int complaint_id FK
        int author_id FK
        varchar note "NULL or non-blank"
        int old_status_id FK
        int new_status_id FK
        timestamptz created_at
    }
```

Plain-text version (in case Mermaid is not displayed):

```
departments 1 ──< categories 1 ──< complaints >── 1 statuses
     │                                 │  │
     └──< users (staff)                │  └──< complaint_updates >── users (author)
                                       │              └── statuses (old / new)
users (student) 1 ──< complaints       └──< assignments >── users (staff, assigned_by)

1 ──<  means "one ... to many"
```

---

## 6. Key design decisions (🟡 Proposed – please approve or change)

**D1. A complaint's department comes from its category. `complaints` has no `department_id`.**
Each category already belongs to exactly one department (R5). Storing the department again
in `complaints` would allow contradictions (e.g. a "Wi-Fi" complaint saved under "Hostel Office").
Leaving it out keeps the design in third normal form. The API can still send `department` as a
name by joining complaint → category → department.

> **Required Student Module changes during later integration (not done now):**
> 1. Remove the **department dropdown** from the Submit Complaint form (`student_submit_complaint.html`, `student-submit-complaint.js`).
> 2. Remove the **`department_id` field** from the `POST /api/student/complaints` request body, from the form validation (`student-validation.js`), and from the `400` error keys.
> 3. `GET /api/student/complaint-options` no longer needs `departments` for the form.
> 4. The backend must **ignore or reject** a `department_id` sent in the body, never store it.
>
> These changes belong to Member 2 and will be made only when integration is agreed.

**D2. The current status and `updated_at` are stored on `complaints`, and the full history is in `complaint_updates`.**
Strictly, the current status could be calculated from the newest update, but every list page
and dashboard count would then need a complicated query. Storing it once on `complaints` is a
small, deliberate repetition.

**When `complaints.updated_at` changes.** It is set to the current time whenever complaint activity is recorded:

| Activity | Rows written in the same transaction |
|---|---|
| A **progress note** is added | insert `complaint_updates` row (note) + set `complaints.updated_at` |
| The **status changes** | insert `complaint_updates` row (old/new status) + set `complaints.status_id` + set `complaints.updated_at` |
| A complaint is **assigned** for the first time | insert `assignments` row + set `complaints.updated_at` |
| A complaint is **reassigned** | fill `unassigned_at` on the current `assignments` row + insert the new `assignments` row + set `complaints.updated_at` |

When a complaint is first created, `updated_at` equals `created_at` (both default to `now()`).

**Rule:** for each activity, all of its rows are written in **one transaction**, so either all of
them are saved or none are. `updated_at` can then never disagree with the complaint's history.
(PostgreSQL triggers could do this automatically, but setting it in the Flask code is proposed, as in D5.)

**D3. Assignments keep a history** (`unassigned_at` empty = current), with at most one current assignment per complaint.

**D4. Roles are a column with a `CHECK` rule**, because there are only three fixed roles and no `roles` table is in the approved list.

**D5. Rules the backend must check (the database cannot check them across tables):**
- `complaints.student_id` must point to a user whose role is **Student**.
- `assignments.staff_id` must point to a **Staff** user **whose department is the same as the department of the complaint's category**.
- `assignments.assigned_by_id`, if given, must point to a **Staff** or **Admin** user.
- A new complaint always starts with status **Open**. Students cannot set the status.
- Only staff/admin may change a status (integration question S3).
- Emails are saved trimmed and in lower case (Section 3.2).
- Blank notes are saved as NULL (Section 3.7).

(PostgreSQL *triggers* could enforce the cross-table rules, but they add complexity. Checking them in the Flask code is proposed.)

**D6. Categories are identified by id, not by name.**
Category names are unique only within a department (Section 3.3). Recommended Student Module
changes during integration (not done now):
- The My Complaints category filter should compare **`category_id`**, not the name
  (e.g. `?category=3` instead of `?category=Other`).
- The `Complaint` JSON should therefore also include **`category_id`**.
- The category dropdown should show the department next to the name, so two categories
  with the same name can be told apart. `complaint-options` would send `{id, name, department}` for each category.

**D7. Recommended answer to M13: Yes – create a first update when a complaint is submitted.**
In the **same transaction** as inserting the complaint, the backend inserts one `complaint_updates` row:
`author_id` = the student, `note` = "Complaint submitted.", `old_status_id` = empty, `new_status_id` = **Open**.
Every complaint then has a complete history from its first moment, and the Student Module's update
history shows the submission (as its sample data already does).

**D8. Deleting a complaint must never silently delete its history.**
- **What RESTRICT does:** all foreign keys use `ON DELETE RESTRICT`. PostgreSQL **refuses** to delete a
  complaint while any assignment or complaint update still points to it. Existing history is therefore
  never deleted as a side effect.
- **What RESTRICT does NOT do:** it does **not** stop deleting a complaint that has **no** child rows
  (no assignments and no updates). Such a complaint can be deleted, and nothing records that it existed.
  RESTRICT also does not stop someone deleting the child rows themselves first.
- If D7 is approved (O2), every complaint gets an update at submission, so every complaint has a child
  row and RESTRICT blocks its deletion. **D7 is not approved yet**, so this protection cannot be relied on yet.
- **Recommendation: no complaint deletion endpoint.** The backend should offer no route that deletes a
  complaint, an assignment or a complaint update. A finished complaint is ended by setting its status
  to **Closed**, and a reassignment fills `unassigned_at` instead of deleting the old assignment.
- When the models are written later, the SQLAlchemy relationships must **not** use
  `cascade="all, delete-orphan"` on `assignments` or `complaint_updates`, because that would delete the
  history in Python before the database could stop it.
- No soft-delete columns (such as `is_deleted`) and no archive tables are added. If the team later
  needs a way to remove complaints (for example test data), that is a new decision (O5).

---

## 7. Indexes (🟡 Proposed)

Primary keys and `UNIQUE` rules get an index automatically. PostgreSQL does **not**
automatically index foreign keys, so each foreign key was reviewed. An index is added only
where there is a real query that needs it.

**Indexes created automatically by the rules above**

| Index | Comes from |
|---|---|
| `departments (name)` | `UNIQUE` |
| `users (firebase_uid)` | `UNIQUE` – used on **every** request to find the logged-in user |
| `users (lower(email))` | unique index (Section 3.2) |
| `categories (department_id, name)` | `UNIQUE (department_id, name)`. Because `department_id` comes first, this index also serves "all categories of a department", so no separate index is needed on `categories (department_id)`. |
| `statuses (name)`, `statuses (sort_order)` | `UNIQUE` |
| `assignments (complaint_id) WHERE unassigned_at IS NULL` | partial unique index (D3) – also finds a complaint's **current** assignment |

**Extra indexes added**

| Index on | Query / use case that needs it |
|---|---|
| `complaints (student_id)` | "My complaints" list and dashboard counts for the logged-in student |
| `complaints (category_id)` | Category filter; staff seeing complaints of their department (department → categories → complaints) |
| `complaints (status_id)` | Staff/admin lists of active complaints (Open, In Progress). Over time most complaints are Closed, so filtering for active ones is selective. |
| `users (department_id)` | Listing staff of a department when choosing who to assign; the D5 same-department check |
| `assignments (staff_id)` | "Complaints assigned to me" for staff |
| `assignments (complaint_id, assigned_at)` | Assignment **history** on the complaint details page. The partial index above only covers the current row. |
| `complaint_updates (complaint_id, created_at)` | Update history of one complaint, in time order (details page and dashboard) |

**Foreign keys reviewed and deliberately NOT indexed**

| Column | Why no index (for now) |
|---|---|
| `complaint_updates.author_id` | No planned screen lists updates by author. It would only speed up the RESTRICT check when a **user** is deleted, which is rare (and is refused anyway if the user has history). Add it if an "activity by user" view is approved. |
| `assignments.assigned_by_id` | Optional column; no planned query filters by it. Same rare user-deletion reason as above. |
| `complaint_updates.old_status_id`, `new_status_id` | No query searches updates by status. Joining an update to its status name uses `statuses.id`, which is already indexed. `statuses` has 4 rows that are never deleted. |

---

## 8. Normalisation check

- **1NF:** every column holds one value; no lists inside a column.
- **2NF:** every table has a single-column key (`id`), so no partial dependencies are possible.
- **3NF:** non-key columns depend only on the key. A complaint's department is **not** stored
  (it depends on the category, D1). Status names are stored once in `statuses`, not repeated as text.
- **The one deliberate exception:** `complaints.status_id` / `updated_at` repeat information that
  also exists in `complaint_updates` (D2). This is a controlled, documented trade-off for simpler queries.

---

## 9. What was deliberately left out

These are **not** in the requirements, so they are not in the design. Each would need team approval:

| Not included | Reason |
|---|---|
| Password column | Firebase handles passwords (R3) |
| `complaints.department_id` | Derived through the category (D1) |
| Globally unique category names | Not a requirement (R12); replaced by `UNIQUE (department_id, name)` |
| Complaint priority, attachments, ratings/feedback | Not mentioned anywhere in the project |
| A `roles` table, a `notifications` table, or any 8th table | Only 7 tables are approved (R1) |
| Student's academic department or registration number | Not a stated requirement |
| "Internal / staff-only" flag on updates (`is_internal`) | ❓ Waiting for M11 / S2 (O1). If approved, it is one extra column, not a new table. |
| Soft delete (`is_deleted`), "is active" flags, archive tables | Not required; RESTRICT already protects history (D8). Needs approval (O5). |

---

## 10. Proposed answers to the Student Module's database questions

From `docs/student-module-integration.md`, Part C1. **All are proposals until the team approves them.**

| ID | Proposed answer |
|---|---|
| M1 | Section 3 of this document |
| M2 | Through the category: complaint → category → department (D1) |
| M3 | Yes, each category belongs to one department, so the student should **not** choose a department. The dropdown and `department_id` field are removed during integration (D1). |
| M4 | Current status = `complaints.status_id`; last updated = `complaints.updated_at` (D2) |
| M5 | Yes: Open, In Progress, Resolved, Closed, ordered by `statuses.sort_order` |
| M6 | `users.firebase_uid` links to Firebase; `users.role` stores the role. ❓ Who creates the row on first login is for the authentication owner (O4). |
| M7 | Title `VARCHAR(100)`, description `VARCHAR(1000)`, which match the form exactly |
| M8 | `TIMESTAMPTZ` (time-zone-aware point in time). API responses always send UTC in ISO 8601 with `Z`, whole seconds, e.g. `2026-11-21T09:15:00Z` |
| M9 | `complaints.student_id` |
| M10 | `complaint_updates.old_status_id` / `new_status_id` |
| M11 | ❓ **Still open** – team must confirm whether internal notes exist (O1). Not in the design yet. |
| M12 | History in `assignments`; current = the row with empty `unassigned_at` |
| M13 | **Recommended: Yes** – first update "Complaint submitted." with new status Open, in the same transaction (D7) |

Field mapping (fills in worksheet C4 of the integration doc, **proposal only**):

| JSON field | Database source |
|---|---|
| `complaint.id`, `title`, `description`, `created_at`, `updated_at` | `complaints` columns of the same name |
| `complaint.category_id` (🟡 new, D6) | `complaints.category_id` |
| `complaint.category` | `categories.name` via `complaints.category_id` |
| `complaint.department` | `departments.name` via `complaints.category_id` → `categories.department_id` (D1) |
| `complaint.status` | `statuses.name` via `complaints.status_id` |
| `complaint.assigned_to` | `users.full_name` of the current assignment's `staff_id` (row with empty `unassigned_at`), or `null` |
| `update.id`, `note`, `created_at` | `complaint_updates` columns of the same name |
| `update.author_name` / `author_role` | `users.full_name` / `users.role` via `author_id` |
| `update.old_status` / `new_status` | `statuses.name` via `old_status_id` / `new_status_id` |
| `categories[]` in `complaint-options` | `categories.id`, `categories.name`, plus 🟡 `department` = `departments.name` (D6) |
| `departments[]` in `complaint-options` | 🟡 No longer needed by the Submit form (D1) |
| `statuses[]` in `complaint-options` | `statuses.name` ordered by `sort_order` |
| `POST` body `category_id` | `complaints.category_id` |
| `POST` body `department_id` | 🟡 **Not stored.** Removed from the form during integration (D1). |

---

## 11. Next steps (each needs approval first)

1. Team reviews and approves this design, and answers the open decisions in Section 12.
2. Write the 7 models in `app/models.py`.
3. Create the first migration with Flask-Migrate and apply it to a local database.
4. Insert the starting `statuses` rows and sample departments/categories.
5. During integration, Member 2 makes the Student Module changes listed in D1 and D6.

---

## 12. Open decisions (❓ need team confirmation)

| ID | Question | Current design |
|---|---|---|
| O1 | Can staff write **internal (staff-only) notes** that students must not see? (M11 / S2) | Not supported. No `is_internal` column. |
| O2 | Approve the **recommended "Yes" for M13** (automatic first update on submission)? Until approved, a complaint with no updates or assignments can still be deleted (D8). | Recommended (D7), **not yet approved** |
| O3 | Must every assignment record **who made it**? If yes, `assigned_by_id` becomes NOT NULL. | Optional |
| O4 | Who creates the `users` row on first login, and how is the role set? (M6) | Authentication owner to decide |
| O5 | Is any way of **removing complaints** needed (e.g. test data)? | No deletion endpoint recommended; RESTRICT protects existing history only (D8) |
| O6 | Approve the Student Module integration changes: remove the department dropdown and `department_id` (D1), filter categories by id (D6) | Recommended |
| O7 | Approve the remaining 🟡 proposals: staff belong to one department, current status on `complaints` (D2), assignment history (D3) | Recommended |

## Change log

| Date | Change |
|---|---|
| 2026-11-24 | First draft (Member 1). |
| 2026-11-24 | Revision 2 after review: category names unique per department (R12, D6); D1 integration changes spelled out; blank-note `CHECK`; email normalisation + unique `lower(email)` index; same-department assignment check; foreign-key index review; M13 recommended Yes (D7); all foreign keys `RESTRICT` to protect history (D8); `assigned_by_id` stays optional; open decisions collected in Section 12. |
| 2026-11-24 | Revision 3 (final corrections): users role/department `CHECK` now also forbids a department for Student and Admin; `statuses` name and sort-order `CHECK` rules; D8 explains what RESTRICT does and does not prevent, and recommends no deletion endpoint; `TIMESTAMPTZ` explanation and UTC `Z` API format corrected; `updated_at` activities and transaction rule listed in D2. |
