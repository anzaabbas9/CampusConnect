# CampusConnect – Smart University Help Desk Management System

## Database Design Document

| | |
|---|---|
| **Course** | Database Systems (BSCS) |
| **Project** | CampusConnect – Smart University Help Desk Management System |
| **Submitted by** | *[names and roll numbers – to be completed]* |
| **Submitted to** | *[instructor, department, university – to be completed]* |
| **Database system** | PostgreSQL 19 |
| **Schema version** | Migration `ae85c6eaeb76` (the only migration) |
| **Document date** | 20 December 2026 |

## Contents

1. [Project Introduction](#1-project-introduction)
2. [Conceptual Database Design](#2-conceptual-database-design)
3. [Logical Database Design](#3-logical-database-design)
4. [Normalization](#4-normalization)
5. [Conclusion](#5-conclusion)

Appendices: [A. Assumptions and conventions](#appendix-a-assumptions-and-conventions) ·
[B. Sources](#appendix-b-sources)

**Figures**

| Figure | Title | Section |
|---|---|---|
| 1 | ER diagram: entities and relationships | 2.4 |
| 2 | ER diagram: attributes of each entity | 2.4 |
| 3 | EER diagram: specialization of USER | 2.5 |
| 4 | Relational schema diagram | 3.3 |

**How to read this document.** Section 2 describes the *conceptual* design: the real-world things and how they are
related, independent of any database product. Section 3 describes the *logical* design: the seven relations that are
actually implemented in PostgreSQL. In Section 2, entity names are written in capitals (COMPLAINT). In Sections 3 and 4,
the implemented tables and columns are written in code style (`complaints`, `category_id`).

---

## 1. Project Introduction

### 1.1 Background

Students of a university regularly need help from its offices: a laboratory computer does not work, a fee voucher is
wrong, or a result is missing. Different offices are responsible for different problems. CampusConnect is a web-based
help desk where a student submits such a problem as a **complaint**, and the responsible office handles it until it is
closed.

### 1.2 Problem statement

When complaints are handled in person, on paper or by e-mail, typical problems are:

- The student does not know which office is responsible.
- Nobody can see who is working on a complaint, or whether anybody is.
- The student cannot follow the progress.
- The history (who did what, and when) is lost or spread over several places.
- The same facts are written down several times and begin to contradict each other.

The project needs a central database that stores every complaint once, connects it to the responsible department and
staff member, and keeps its complete history.

### 1.3 Objectives

1. Store users, departments, categories, complaints, assignments and progress updates in one relational database.
2. Find the responsible department of every complaint through its category.
3. Record which staff member is, or was, responsible for each complaint.
4. Keep a history of notes and status changes that cannot be deleted by accident.
5. Protect the data with keys, foreign keys and other constraints in the database itself.
6. Avoid redundancy by designing relations that satisfy the normal forms.

### 1.4 Scope

| In scope (implemented) | Not part of the database |
|---|---|
| Submitting and following complaints | Passwords (they are managed by Firebase Authentication) |
| Departments and their complaint categories | Students' study programmes or registration numbers |
| Assigning and reassigning complaints to staff | Priorities, file attachments, ratings |
| Progress notes and status changes | Notifications |
| Users with three roles | Private (staff-only) notes |

### 1.5 System users and roles

| Role | Main activities | Belongs to a department? |
|---|---|---|
| **Student** | Submits complaints and follows their progress | No |
| **Staff** | Works on assigned complaints: writes notes and changes the status | Yes, exactly one |
| **Admin** | Sees all complaints, assigns them, manages users, departments and categories | No |

A "department" in this project is an office that **handles** complaints. It is not a student's study department.

### 1.6 Technologies used

| Layer | Technology |
|---|---|
| Database management system | PostgreSQL 19 |
| Data access (object-relational mapping) | SQLAlchemy with Flask-SQLAlchemy |
| Database driver | Psycopg 3 |
| Schema versioning | Flask-Migrate (Alembic) |
| Backend | Python with Flask |
| Frontend | HTML, CSS, JavaScript |
| Authentication | Firebase Authentication |

---

## 2. Conceptual Database Design

### 2.1 Entities

Seven entity types were identified.

| # | Entity | Represents | Kind of data |
|---|---|---|---|
| 1 | **DEPARTMENT** | A university office that handles complaints | Reference data |
| 2 | **USER** | A person who uses the system: student, staff member or admin | Master data |
| 3 | **CATEGORY** | A type of complaint that a department handles | Reference data |
| 4 | **STATUS** | A state of a complaint: Open, In Progress, Resolved or Closed | Reference data |
| 5 | **COMPLAINT** | A problem submitted by a student; the central entity | Transaction data |
| 6 | **ASSIGNMENT** | The responsibility of one staff member for one complaint during a period | Transaction data (history) |
| 7 | **COMPLAINT_UPDATE** | One event in the life of a complaint: a note, a status change, or both | Transaction data (history) |

### 2.2 Entities and their attributes

All attributes are **simple** (atomic) and **single-valued**. There are no composite or multivalued attributes.
Connections to other entities are relationships (Section 2.3), so no foreign keys appear here.

**DEPARTMENT**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| name | Name of the office | Key attribute (unique) |
| created_at | When the department was recorded | |

**USER**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| firebase_uid | Identifier of the person's Firebase account | Key attribute (unique) |
| full_name | Name of the person | Treated as one value; the system never uses its parts |
| email | E-mail address | Key attribute (unique, ignoring capital letters) |
| role | Student, Staff or Admin | Defines the specialization in Section 2.5 |
| created_at | When the user was recorded | |

**CATEGORY**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| name | Name of the category | Unique **within its department** only. For example, every department has "Other" |

**STATUS**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| name | Open, In Progress, Resolved or Closed | Key attribute (unique) |
| sort_order | Position in the workflow, 1 to 4 | Key attribute (unique) |

**COMPLAINT**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier (the complaint number) | Key attribute |
| title | Short summary | 5 to 100 characters |
| description | Full explanation | 20 to 1000 characters |
| created_at | When it was submitted | |
| updated_at | Time of the latest activity | |

**ASSIGNMENT**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| assigned_at | Start of the responsibility | |
| unassigned_at | End of the responsibility | Optional. No value means that this is the **current** assignment |

**COMPLAINT_UPDATE**

| Attribute | Meaning | Remarks |
|---|---|---|
| id | Identifier | Key attribute |
| note | Text of the progress note | Optional, if the status changes |
| created_at | When it was written | |

**Derived information.** Two facts are deliberately not attributes, because they can be derived:

- The **responsible department** of a complaint: COMPLAINT → CATEGORY → DEPARTMENT.
- Whether an assignment is **current**: it is current if unassigned_at has no value.

### 2.3 Relationships, cardinality and participation

Structural constraints are written as **(min, max)** next to an entity: how often one instance of *that* entity takes
part in the relationship. A minimum of 1 means **total** (mandatory) participation; 0 means **partial** (optional).

| # | Relationship | Entity A (min, max) | Entity B (min, max) | Ratio A : B | Meaning |
|---|---|---|---|---|---|
| R1 | **OWNS** | DEPARTMENT (0, N) | CATEGORY (1, 1) | 1 : N | Every category belongs to exactly one department |
| R2 | **EMPLOYS** | DEPARTMENT (0, N) | USER (0, 1) | 1 : N | A staff member works in exactly one department; students and admins in none |
| R3 | **SUBMITS** | USER (0, N) | COMPLAINT (1, 1) | 1 : N | Every complaint is submitted by exactly one student |
| R4 | **CLASSIFIES** | CATEGORY (0, N) | COMPLAINT (1, 1) | 1 : N | Every complaint has exactly one category |
| R5 | **IS_CURRENT_STATUS_OF** | STATUS (0, N) | COMPLAINT (1, 1) | 1 : N | Every complaint has exactly one current status |
| R6 | **HAS_ASSIGNMENT** | COMPLAINT (0, N) | ASSIGNMENT (1, 1) | 1 : N | A complaint can be assigned several times, but has **at most one current** assignment |
| R7 | **IS_RESPONSIBLE_IN** | USER (0, N) | ASSIGNMENT (1, 1) | 1 : N | Every assignment names exactly one responsible staff member |
| R8 | **MAKES** | USER (0, N) | ASSIGNMENT (0, 1) | 1 : N | The person who made the assignment; may be unknown |
| R9 | **HAS_UPDATE** | COMPLAINT (0, N) | COMPLAINT_UPDATE (1, 1) | 1 : N | The history of a complaint |
| R10 | **WRITES** | USER (0, N) | COMPLAINT_UPDATE (1, 1) | 1 : N | Every update has exactly one author |
| R11 | **IS_OLD_STATUS_IN** | STATUS (0, N) | COMPLAINT_UPDATE (0, 1) | 1 : N | Status before a change |
| R12 | **IS_NEW_STATUS_IN** | STATUS (0, N) | COMPLAINT_UPDATE (0, 1) | 1 : N | Status after a change |

Remarks:

- **Minimum values.** The table shows what the database guarantees. The application is stricter in two places: it
  creates a first update together with every new complaint (R9 is then at least 1), and it creates the category "Other"
  together with every new department (R1 is then at least 1).
- **The M:N relationship.** A staff member handles many complaints, and over time a complaint can be handled by several
  staff members. This is a many-to-many relationship between COMPLAINT and USER with its own attributes (assigned_at,
  unassigned_at). The same staff member may also get the same complaint again later. ASSIGNMENT is therefore modelled as
  an **associative entity**, which replaces the M:N relationship by the two 1:N relationships R6 and R7.
- **No weak entities.** ASSIGNMENT and COMPLAINT_UPDATE are *existence-dependent*: they cannot exist without a
  complaint. They are still strong (regular) entities, because each one has its own complete key (id) and does not need
  the key of COMPLAINT to be identified.

### 2.4 ER diagram

**Figure 1. ER diagram: entities and relationships (Chen notation).** Rectangle = entity, diamond = relationship,
(min, max) = participation of the entity on that line. Attributes are shown in Figure 2.

```mermaid
flowchart TB
    D["DEPARTMENT"]
    U["USER"]
    C["CATEGORY"]
    CO["COMPLAINT"]
    A["ASSIGNMENT"]
    CU["COMPLAINT_UPDATE"]
    S["STATUS"]

    R1{"OWNS"}
    R2{"EMPLOYS"}
    R3{"SUBMITS"}
    R4{"CLASSIFIES"}
    R5{"IS_CURRENT_<br/>STATUS_OF"}
    R6{"HAS_<br/>ASSIGNMENT"}
    R7{"IS_RESPONSIBLE_<br/>IN"}
    R8{"MAKES"}
    R9{"HAS_UPDATE"}
    R10{"WRITES"}
    R11{"IS_OLD_<br/>STATUS_IN"}
    R12{"IS_NEW_<br/>STATUS_IN"}

    U ---|"(0,N)"| R10 ---|"(1,1)"| CU
    D ---|"(0,N)"| R1 ---|"(1,1)"| C
    U ---|"(0,N)"| R3 ---|"(1,1)"| CO
    U ---|"(0,N)"| R8 ---|"(0,1)"| A
    CO ---|"(1,1)"| R5 ---|"(0,N)"| S
    CO ---|"(0,N)"| R9 ---|"(1,1)"| CU
    D ---|"(0,N)"| R2 ---|"(0,1)"| U
    C ---|"(0,N)"| R4 ---|"(1,1)"| CO
    CU ---|"(0,1)"| R11 ---|"(0,N)"| S
    CO ---|"(0,N)"| R6 ---|"(1,1)"| A
    CU ---|"(0,1)"| R12 ---|"(0,N)"| S
    U ---|"(0,N)"| R7 ---|"(1,1)"| A

    classDef entity fill:#dbe7ff,stroke:#1d4ed8,color:#111827
    classDef relationship fill:#fff4d6,stroke:#b45309,color:#111827
    class D,U,C,CO,A,CU,S entity
    class R1,R2,R3,R4,R5,R6,R7,R8,R9,R10,R11,R12 relationship
```

**Figure 2. ER diagram: attributes of each entity.** Oval = attribute, underlined = key attribute.

```mermaid
flowchart LR
    D1(["<u>id</u>"]) & D2(["<u>name</u>"]) --- D["DEPARTMENT"] --- D3(["created_at"])
    U1(["<u>id</u>"]) & U2(["<u>firebase_uid</u>"]) & U3(["<u>email</u>"]) --- U["USER"] --- U4(["full_name"]) & U5(["role"]) & U6(["created_at"])
    C1(["<u>id</u>"]) --- C["CATEGORY"] --- C2(["name"])
    S1(["<u>id</u>"]) & S2(["<u>name</u>"]) --- S["STATUS"] --- S3(["<u>sort_order</u>"])
    CO1(["<u>id</u>"]) & CO2(["title"]) --- CO["COMPLAINT"] --- CO3(["description"]) & CO4(["created_at"]) & CO5(["updated_at"])
    A1(["<u>id</u>"]) --- A["ASSIGNMENT"] --- A2(["assigned_at"]) & A3(["unassigned_at"])
    CU1(["<u>id</u>"]) --- CU["COMPLAINT_UPDATE"] --- CU2(["note"]) & CU3(["created_at"])

    classDef entity fill:#dbe7ff,stroke:#1d4ed8,color:#111827
    classDef attribute fill:#e9f7ef,stroke:#15803d,color:#111827
    class D,U,C,S,CO,A,CU entity
    class D1,D2,D3,U1,U2,U3,U4,U5,U6,C1,C2,S1,S2,S3,CO1,CO2,CO3,CO4,CO5,A1,A2,A3,CU1,CU2,CU3 attribute
```

### 2.5 EER diagram: is a specialization justified?

The Enhanced ER (EER) model adds specialization and generalization. Each entity was examined for meaningful subclasses.
Only **USER** has them.

| Question | Answer for USER |
|---|---|
| Are there clear subclasses? | Yes: STUDENT, STAFF and ADMIN |
| Do they take part in different relationships? | Yes. Only STAFF works in a department and is responsible for complaints; only STUDENT submits complaints |
| Do they have attributes of their own? | **No.** All three have the same attributes |

The specialization is therefore meaningful, but small: its value is that it states *who* may take part in each
relationship. Figure 1 cannot show this. There, EMPLOYS is optional for USER. In the EER diagram, it becomes mandatory
for STAFF and does not exist for STUDENT and ADMIN.

**Figure 3. EER diagram: specialization of USER.** Only the parts that differ from Figure 1 are shown; all other
entities and relationships stay the same. **d** = disjoint, **⊂** = subclass, thick line = total specialization.

```mermaid
flowchart TB
    U["USER"]
    SP(("d"))
    ST["STUDENT"]
    SF["STAFF"]
    AD["ADMIN"]
    R3{"SUBMITS"}
    R2{"EMPLOYS"}
    R7{"IS_RESPONSIBLE_<br/>IN"}
    CO["COMPLAINT"]
    D["DEPARTMENT"]
    A["ASSIGNMENT"]

    U ===|"role"| SP
    SP ---|"⊂ 'Student'"| ST
    SP ---|"⊂ 'Staff'"| SF
    SP ---|"⊂ 'Admin'"| AD
    ST ---|"(0,N)"| R3 ---|"(1,1)"| CO
    SF ---|"(1,1)"| R2 ---|"(0,N)"| D
    SF ---|"(0,N)"| R7 ---|"(1,1)"| A

    classDef entity fill:#dbe7ff,stroke:#1d4ed8,color:#111827
    classDef subclass fill:#ede4ff,stroke:#6d28d9,color:#111827
    classDef relationship fill:#fff4d6,stroke:#b45309,color:#111827
    class U,CO,D,A entity
    class ST,SF,AD subclass
    class R2,R3,R7 relationship
```

The database itself enforces the EMPLOYS part with a `CHECK` constraint. The application enforces the other two parts
(Section 3.6).

Characteristics of the specialization:

| Property | Decision | Reason |
|---|---|---|
| Defining attribute | role (attribute-defined) | The value of role decides the subclass |
| Disjointness | **Disjoint** | role holds exactly one value, so nobody is student and staff at the same time |
| Completeness | **Total** | role is required and only three values are allowed, so every user belongs to a subclass |

MAKES and WRITES stay with the superclass USER, because users of more than one subclass can take part in them: the
application allows Staff and Admin users to make assignments, and students (on submission) and staff to write updates.

> **Conceptual design and implementation differ here.** STUDENT, STAFF and ADMIN are *not* tables. All users are stored
> in the single relation `users` with the column `role`. Section 3.1 (step 5) explains why.

**Where no specialization was made.** A COMPLAINT_UPDATE can contain a note, a status change, or both. These are optional
values of the same kind of event, not separate kinds of entity. No subclasses were invented for it.

---

## 3. Logical Database Design

### 3.1 Mapping the ER/EER model to relations

The standard ER-to-relational mapping steps were applied:

| Step | Rule | Result in CampusConnect |
|---|---|---|
| 1. Strong entities | Each becomes a relation with its simple attributes; a key is chosen as primary key | All 7 entities became relations. `id` is the primary key everywhere |
| 2. Weak entities | Relation with the owner's key | Not applicable: there are none (Section 2.3) |
| 3. 1:1 relationships | Foreign key on one side | Not applicable: there are none |
| 4. 1:N relationships | The primary key of the "1" side becomes a foreign key on the "N" side | All 12 relationships became 12 foreign keys (next table) |
| 5. Specialization | One of several options, see below | One relation `users` with the type attribute `role` |
| 6. M:N relationships | A separate relation | COMPLAINT–staff became `assignments`, already modelled as an associative entity |
| 7. Multivalued attributes | A separate relation | Not applicable: there are none |

**Mapping of entities**

| Conceptual entity | Implemented relation |
|---|---|
| DEPARTMENT | `departments` |
| USER with STUDENT, STAFF and ADMIN | `users` |
| CATEGORY | `categories` |
| STATUS | `statuses` |
| COMPLAINT | `complaints` |
| ASSIGNMENT | `assignments` |
| COMPLAINT_UPDATE | `complaint_updates` |

**Mapping of relationships**

| # | Relationship | Foreign key | References | Null allowed? |
|---|---|---|---|---|
| R1 | OWNS | `categories.department_id` | `departments.id` | No |
| R2 | EMPLOYS | `users.department_id` | `departments.id` | Yes (required for staff only) |
| R3 | SUBMITS | `complaints.student_id` | `users.id` | No |
| R4 | CLASSIFIES | `complaints.category_id` | `categories.id` | No |
| R5 | IS_CURRENT_STATUS_OF | `complaints.status_id` | `statuses.id` | No |
| R6 | HAS_ASSIGNMENT | `assignments.complaint_id` | `complaints.id` | No |
| R7 | IS_RESPONSIBLE_IN | `assignments.staff_id` | `users.id` | No |
| R8 | MAKES | `assignments.assigned_by_id` | `users.id` | Yes |
| R9 | HAS_UPDATE | `complaint_updates.complaint_id` | `complaints.id` | No |
| R10 | WRITES | `complaint_updates.author_id` | `users.id` | No |
| R11 | IS_OLD_STATUS_IN | `complaint_updates.old_status_id` | `statuses.id` | Yes |
| R12 | IS_NEW_STATUS_IN | `complaint_updates.new_status_id` | `statuses.id` | Yes |

Total participation of the "N" side became `NOT NULL`; partial participation became a nullable foreign key.

**Mapping of the specialization.** A specialization can be mapped to separate relations for the superclass and the
subclasses, to relations for the subclasses only, or to a single relation with a type attribute. The **single relation**
was chosen, because the subclasses have no attributes of their own. Separate tables would contain little more than a
key and would need additional joins. The only difference between the subclasses, the department, is enforced by a
`CHECK` constraint on `users`:

```sql
CHECK (
    (role = 'Staff' AND department_id IS NOT NULL)
    OR
    (role IN ('Student', 'Admin') AND department_id IS NULL)
)
```

The price is that some rules between tables cannot be expressed by foreign keys, for example "only a *student* submits a
complaint". Section 3.6 lists them.

### 3.2 The seven relations in short form

<ins>Underlined</ins> = primary key, **FK** = foreign key, **UQ** = unique, `?` = null allowed.

- **departments** (<ins>id</ins>, name **UQ**, created_at)
- **users** (<ins>id</ins>, firebase_uid **UQ**, full_name, email **UQ**, role, department_id? **FK**, created_at)
- **categories** (<ins>id</ins>, name, department_id **FK**; **UQ** (department_id, name))
- **statuses** (<ins>id</ins>, name **UQ**, sort_order **UQ**)
- **complaints** (<ins>id</ins>, title, description, student_id **FK**, category_id **FK**, status_id **FK**, created_at, updated_at)
- **assignments** (<ins>id</ins>, complaint_id **FK**, staff_id **FK**, assigned_by_id? **FK**, assigned_at, unassigned_at?)
- **complaint_updates** (<ins>id</ins>, complaint_id **FK**, author_id **FK**, note?, old_status_id? **FK**, new_status_id? **FK**, created_at)

### 3.3 Relational schema diagram

**Figure 4. Relational schema diagram of the implemented database (crow's-foot notation).** `||` = exactly one,
`|o` = zero or one, `o{` = zero or many.

```mermaid
erDiagram
    departments ||--o{ categories : "owns"
    departments |o--o{ users : "employs"
    categories ||--o{ complaints : "classifies"
    users ||--o{ complaints : "submits"
    statuses ||--o{ complaints : "is current status of"
    complaints ||--o{ assignments : "has"
    users ||--o{ assignments : "is responsible in"
    users |o--o{ assignments : "makes"
    complaints ||--o{ complaint_updates : "has"
    users ||--o{ complaint_updates : "writes"
    statuses |o--o{ complaint_updates : "is old status in"
    statuses |o--o{ complaint_updates : "is new status in"

    departments {
        integer id PK
        varchar name UK
        timestamptz created_at
    }
    users {
        integer id PK
        varchar firebase_uid UK
        varchar full_name
        varchar email UK "ignoring capital letters"
        varchar role "Student, Staff, Admin"
        integer department_id FK "null unless Staff"
        timestamptz created_at
    }
    categories {
        integer id PK
        varchar name "unique per department"
        integer department_id FK
    }
    statuses {
        integer id PK
        varchar name UK
        smallint sort_order UK
    }
    complaints {
        integer id PK
        varchar title
        varchar description
        integer student_id FK
        integer category_id FK
        integer status_id FK
        timestamptz created_at
        timestamptz updated_at
    }
    assignments {
        integer id PK
        integer complaint_id FK
        integer staff_id FK
        integer assigned_by_id FK "null allowed"
        timestamptz assigned_at
        timestamptz unassigned_at "null = current"
    }
    complaint_updates {
        integer id PK
        integer complaint_id FK
        integer author_id FK
        varchar note "null allowed"
        integer old_status_id FK "null allowed"
        integer new_status_id FK "null allowed"
        timestamptz created_at
    }
```

### 3.4 Relation details

Every `id` is an `INTEGER` that PostgreSQL generates from a sequence. `TIMESTAMPTZ` means `TIMESTAMP WITH TIME ZONE`.

#### `departments`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `name` | VARCHAR(100) | No | | **UNIQUE** (`uq_departments_name`) |
| `created_at` | TIMESTAMPTZ | No | `now()` | |

#### `users`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `firebase_uid` | VARCHAR(128) | No | | **UNIQUE** (`uq_users_firebase_uid`) |
| `full_name` | VARCHAR(100) | No | | |
| `email` | VARCHAR(255) | No | | **Unique index** on `lower(email)` (`uq_users_email_lower`) |
| `role` | VARCHAR(10) | No | | **CHECK**: 'Student', 'Staff' or 'Admin' (`ck_users_role`) |
| `department_id` | INTEGER | Yes | | **FK** → `departments.id`; **CHECK** with `role` (`ck_users_role_department`) |
| `created_at` | TIMESTAMPTZ | No | `now()` | |

There is no password column: Firebase Authentication manages the passwords, and `firebase_uid` connects the two systems.

#### `categories`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `name` | VARCHAR(100) | No | | Part of **UNIQUE** (`department_id`, `name`) (`uq_categories_department_id_name`) |
| `department_id` | INTEGER | No | | **FK** → `departments.id`; part of the same **UNIQUE** |

#### `statuses`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `name` | VARCHAR(30) | No | | **UNIQUE** (`uq_statuses_name`); **CHECK**: one of the four names (`ck_statuses_name`) |
| `sort_order` | SMALLINT | No | | **UNIQUE** (`uq_statuses_sort_order`); **CHECK**: fits the name (`ck_statuses_name_sort_order`) |

The second `CHECK` allows only the pairs (Open, 1), (In Progress, 2), (Resolved, 3) and (Closed, 4).

#### `complaints`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `title` | VARCHAR(100) | No | | **CHECK**: at least 5 characters without outer spaces (`ck_complaints_title_min_length`) |
| `description` | VARCHAR(1000) | No | | **CHECK**: at least 20 characters without outer spaces (`ck_complaints_description_min_length`) |
| `student_id` | INTEGER | No | | **FK** → `users.id` |
| `category_id` | INTEGER | No | | **FK** → `categories.id` |
| `status_id` | INTEGER | No | | **FK** → `statuses.id` |
| `created_at` | TIMESTAMPTZ | No | `now()` | |
| `updated_at` | TIMESTAMPTZ | No | `now()` | Set by the application with every activity |

There is deliberately **no** `department_id` here (Section 4.6).

#### `assignments`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `complaint_id` | INTEGER | No | | **FK** → `complaints.id`; **partial unique index** (see below) |
| `staff_id` | INTEGER | No | | **FK** → `users.id` |
| `assigned_by_id` | INTEGER | Yes | | **FK** → `users.id` |
| `assigned_at` | TIMESTAMPTZ | No | `now()` | |
| `unassigned_at` | TIMESTAMPTZ | Yes | | **CHECK**: null or not before `assigned_at` (`ck_assignments_unassigned_after_assigned`) |

The partial unique index guarantees **at most one current assignment** per complaint:

```sql
CREATE UNIQUE INDEX uq_assignments_current_complaint_id
    ON assignments (complaint_id) WHERE unassigned_at IS NULL;
```

#### `complaint_updates`

| Column | Type | Null | Default | Key / constraint |
|---|---|---|---|---|
| `id` | INTEGER | No | sequence | **PK** |
| `complaint_id` | INTEGER | No | | **FK** → `complaints.id` |
| `author_id` | INTEGER | No | | **FK** → `users.id` |
| `note` | VARCHAR(1000) | Yes | | **CHECK**: null or not blank (`ck_complaint_updates_note_not_blank`) |
| `old_status_id` | INTEGER | Yes | | **FK** → `statuses.id` |
| `new_status_id` | INTEGER | Yes | | **FK** → `statuses.id` |
| `created_at` | TIMESTAMPTZ | No | `now()` | |

Two further `CHECK` constraints concern several columns:

| Constraint | Rule |
|---|---|
| `ck_complaint_updates_note_or_status` | An update contains a note, a new status, or both |
| `ck_complaint_updates_status_change` | If an old status is given, a **different** new status must be given too |

#### Summary of constraints

| Kind | Number |
|---|---|
| Primary keys | 7 |
| Foreign keys | 12 |
| `UNIQUE` constraints | 5 |
| Additional unique indexes (`lower(email)`; current assignment) | 2 |
| `CHECK` constraints | 10 |

Seven non-unique indexes support frequent queries, for example `ix_complaints_student_id` for "my complaints". They do
not change the logical design. The database also contains the technical table `alembic_version`, in which Flask-Migrate
stores the number of the applied migration. It is not part of the design.

### 3.5 Referential integrity

**Referential integrity** means that every foreign key value is either null or the primary key of an existing row. Two
rules follow:

1. **Insert and update:** PostgreSQL rejects, for example, a complaint with a `category_id` that does not exist.
2. **Delete:** all 12 foreign keys are declared `ON DELETE RESTRICT`. A row cannot be deleted while another row refers to it.

`RESTRICT` was chosen instead of `CASCADE` because a help desk must keep its history:

| Attempt to delete | Refused while there are |
|---|---|
| a department | categories or staff members of this department |
| a category | complaints in this category |
| a status | complaints or updates with this status |
| a user | complaints, assignments or updates of this user |
| a complaint | assignments or updates of this complaint |

`RESTRICT` does not protect rows that nothing refers to, such as a single complaint update. The application therefore
has no function that deletes rows from any of the seven relations. `ON UPDATE` was not specified, so PostgreSQL's default `NO ACTION` applies. This has no
practical effect, because `id` values never change.

Because of the foreign keys, data is inserted in this order: `departments` and `statuses`, then `categories` and `users`,
then `complaints`, and finally `assignments` and `complaint_updates`.

### 3.6 Rules outside the database constraints

Some rules involve several tables. Foreign keys and `CHECK` constraints cannot express them, so the application checks
them, with transactions and row locks. They are listed here because the database alone does **not** guarantee them.

| Rule | Reason |
|---|---|
| `complaints.student_id` refers to a user with the role Student | A foreign key cannot test another column of the referenced row |
| `assignments.staff_id` refers to a Staff user | Same reason |
| When a complaint is assigned, the staff member works in the department of the complaint's category | Compares rows of `users`, `complaints` and `categories` |
| `assignments.assigned_by_id` refers to a Staff or Admin user, if given | Same as the first rule |
| A complaint starts with the status Open, and only certain status changes are allowed | Depends on the earlier state |
| `complaints.status_id` and `updated_at` change together with the history | Concerns several tables (Section 4.6) |

### 3.7 Initial data

Two commands insert the reference data into a new database:

| Command | Inserts |
|---|---|
| `seed-statuses` | The four statuses |
| `seed-initial-data` | 5 departments with 21 categories, only if the database has no departments yet |

| Department | Categories |
|---|---|
| Computer Science | Lab equipment issue; Software or internet issue; Classroom issue; Other |
| Administration | Student ID card; General administration; Classroom or facility issue; Other |
| Accounts & Finance | Fee payment issue; Fee voucher issue; Scholarship issue; Other |
| Examination Office | Result issue; Date sheet issue; Registration issue; Transcript or certificate issue; Other |
| Hostel Management | Room maintenance; Electricity or water; Hostel facilities; Other |

The name "Other" appears five times. This shows why a category name is unique only within its department.

---

## 4. Normalization

Normalization organizes attributes into relations so that each fact is stored once. It prevents insertion, update and
deletion **anomalies**.

### 4.1 Definitions

| Term | Meaning |
|---|---|
| Functional dependency X → Y | Two rows with the same value of X always have the same value of Y |
| Trivial dependency | Y is a part of X |
| Superkey | A set of attributes that determines all attributes of the relation |
| Candidate key | A minimal superkey: no attribute can be left out |
| Primary key | The candidate key chosen to identify rows |
| Prime attribute | An attribute that is part of at least one candidate key |
| Partial dependency | A non-prime attribute depends on only a *part* of a candidate key |
| Transitive dependency | A non-prime attribute depends on the key only through another attribute that is not a key |

| Normal form | Condition |
|---|---|
| **1NF** | Every attribute value is atomic, there are no repeating groups, and rows can be identified by a key |
| **2NF** | 1NF, and no non-prime attribute is partially dependent on a candidate key |
| **3NF** | 2NF, and no transitive dependencies. Equivalent test: for every non-trivial X → A, X is a superkey **or** A is prime |
| **BCNF** | For every non-trivial X → Y, X is a superkey (without the exception for prime attributes) |

**How the dependencies were found.** Functional dependencies follow from the *meaning* of the data and the declared
constraints, not from the rows that happen to exist. Each dependency below is supported by a primary key or a uniqueness
rule of the implemented schema.

**Convention for nulls.** When two rows are compared, two nulls count as the same value, as in SQL's `GROUP BY` and
`IS NOT DISTINCT FROM`. This matters only for `users` (Section 4.4).

### 4.2 From unnormalized data to normal forms

> The tables in this section are **teaching examples**. They were never implemented. They use attributes of the real
> schema to show which problems the design avoids. The sample values are invented, except for the names of departments,
> categories and statuses.

**Step 1: to 1NF (remove repeating groups).** Suppose a complaint were stored together with all its updates:

| complaint_id | title | updates (update_id: note) |
|---|---|---|
| 7 | Projector is broken | 21: Complaint submitted.; 22: Technician informed. |

The column *updates* contains several values, so the table is not in 1NF: a single note cannot be addressed or
constrained. The updates are moved to rows of their own, each with its own key and a reference to the complaint. This is
the relation `complaint_updates`. Assignments are separated in the same way.

**Step 2: to 2NF (remove partial dependencies).** Suppose the data of the department were stored with each category:

CATEGORY_FLAT (<ins>department_id, category_name</ins>, department_name, department_created_at)

| department_id | category_name | department_name | department_created_at |
|---|---|---|---|
| 4 | Result issue | Examination Office | t1 |
| 4 | Date sheet issue | Examination Office | t1 |
| 5 | Other | Hostel Management | t2 |

- {department_id, category_name} is a candidate key, and department_id → department_name, department_created_at.
- department_created_at is non-prime and depends on only a *part* of the key. This **partial dependency** violates 2NF.
- department_name is repeated too. It is formally prime, because department names are unique and {department_name,
  category_name} is therefore also a candidate key. This redundancy violates BCNF instead of 2NF.

**Anomalies:** renaming an office means changing many rows (update), an office without categories cannot be stored
(insertion), and deleting the last category loses the office (deletion).

**Solution:** `departments` (<ins>id</ins>, name, created_at) and `categories` (<ins>id</ins>, name, department_id). Both
redundancies disappear.

**Step 3: to 3NF (remove transitive dependencies).** Suppose a complaint contained the names it refers to:

COMPLAINT_FLAT (<ins>complaint_id</ins>, title, student_id, student_name, category_id, category_name, department_id,
department_name, status_id, status_name)

The only candidate key is complaint_id, so the relation is in 2NF. However:

| Dependency chain | Type |
|---|---|
| complaint_id → student_id → student_name | Transitive |
| complaint_id → category_id → category_name, department_id | Transitive |
| complaint_id → category_id → department_id → department_name | Transitive |
| complaint_id → status_id → status_name | Transitive |

These **transitive dependencies** violate 3NF. If the category "Result issue" had 100 complaints, its name and department
would be stored 100 times.

**Solution:** each determinant gets its own relation: `users`, `categories`, `departments` and `statuses`. `complaints`
keeps only the foreign keys. The decomposition is **lossless**, because in every case the common attribute is the key of
the new relation, so a join restores exactly the original rows.

### 4.3 Functional dependencies and keys of the implemented relations

**`departments`**

| Dependency | Supported by |
|---|---|
| id → name, created_at | Primary key |
| name → id, created_at | `uq_departments_name` |

Candidate keys: **{id}** (primary), {name}. Non-prime: created_at.

**`users`**

| Dependency | Supported by |
|---|---|
| id → firebase_uid, full_name, email, role, department_id, created_at | Primary key |
| firebase_uid → id, full_name, email, role, department_id, created_at | `uq_users_firebase_uid` |
| email → id, firebase_uid, full_name, role, department_id, created_at | `uq_users_email_lower` |

Candidate keys: **{id}** (primary), {firebase_uid}, {email}. Non-prime: full_name, role, department_id, created_at.
The unique index on `lower(email)` is even stricter than uniqueness of email: equal e-mails always have equal lower-case
forms, so no two rows can have the same email.

**`categories`**

| Dependency | Supported by |
|---|---|
| id → name, department_id | Primary key |
| {department_id, name} → id | `uq_categories_department_id_name` |

Candidate keys: **{id}** (primary), {department_id, name}. Non-prime: none.
Neither part of the composite key is sufficient: a department has many categories, and "Other" exists in many departments.

**`statuses`**

| Dependency | Supported by |
|---|---|
| id → name, sort_order | Primary key |
| name → id, sort_order | `uq_statuses_name` |
| sort_order → id, name | `uq_statuses_sort_order` |

Candidate keys: **{id}** (primary), {name}, {sort_order}. Non-prime: none.

**`complaints`**

| Dependency | Supported by |
|---|---|
| id → title, description, student_id, category_id, status_id, created_at, updated_at | Primary key |

Candidate key: **{id}** only. A student may submit two complaints with the same title, text and category, so no other
combination is guaranteed to be unique. Non-prime: all other attributes.

**`assignments`**

| Dependency | Supported by |
|---|---|
| id → complaint_id, staff_id, assigned_by_id, assigned_at, unassigned_at | Primary key |

Candidate key: **{id}** only. Non-prime: all other attributes.
- complaint_id is *not* a candidate key. Its unique index covers only rows without unassigned_at; a reassigned complaint
  has several rows.
- {complaint_id, assigned_at} is *not* declared unique (its index is a normal one), so it is not claimed as a key.

**`complaint_updates`**

| Dependency | Supported by |
|---|---|
| id → complaint_id, author_id, note, old_status_id, new_status_id, created_at | Primary key |

Candidate key: **{id}** only. Non-prime: all other attributes.
new_status_id → old_status_id does *not* hold: "In Progress" can follow both "Open" and "Resolved".

### 4.4 Testing the normal forms

**First normal form.** All columns have atomic PostgreSQL types (integer, text, timestamp). There are no arrays, lists or
repeated columns such as note1, note2. `full_name` and `description` are always used as whole values. Every relation has a
primary key. **All seven relations are in 1NF.**

**Second normal form.** A partial dependency needs a candidate key with more than one attribute and a non-prime attribute.

- Six relations have only single-attribute candidate keys, so a partial dependency is impossible.
- `categories` has the composite candidate key {department_id, name}, but no non-prime attribute. Therefore nothing can be
  partially dependent.

**All seven relations are in 2NF.** It would not be enough to say "every primary key is a single column", because 2NF
considers *all* candidate keys.

**Third normal form.** For every dependency in Section 4.3, the left side must be a superkey, or the right side prime.

| Relation | Left sides (determinants) | Are all of them superkeys? | Result |
|---|---|---|---|
| `departments` | {id}, {name} | Yes, both are candidate keys | 3NF |
| `users` | {id}, {firebase_uid}, {email} | Yes, all three are candidate keys | 3NF (see the discussion below) |
| `categories` | {id}, {department_id, name} | Yes, both are candidate keys | 3NF |
| `statuses` | {id}, {name}, {sort_order} | Yes, all three are candidate keys | 3NF |
| `complaints` | {id} | Yes | 3NF |
| `assignments` | {id} | Yes | 3NF |
| `complaint_updates` | {id} | Yes | 3NF |

The foreign keys create no transitive dependencies. For example, category_id determines a department, but only in
`categories`; the department is not an attribute of `complaints`. **All seven relations are in 3NF.**

**Discussion: role and department_id in `users`.** The `CHECK` constraint connects these two attributes, so it must be
tested whether one determines the other:

| Possible dependency | Does it hold? | Counterexample |
|---|---|---|
| role → department_id | No | Two staff members can work in different departments |
| department_id → role | No, with the null convention of Section 4.1 | A student and an admin both have a null department_id, but different roles |

Neither is a functional dependency of the relation, so `users` is in 3NF. One detail should be stated openly: for the rows
where department_id is **not** null, the role is always Staff. This is a *conditional* dependency. If nulls were treated as
never equal, department_id → role would count as a dependency and would violate 3NF. The relation would then have to be
split by adding STAFF (user_id, department_id). This was not done, because the `CHECK` constraint already makes
contradictory rows impossible, and a separate table would add a join without adding information.

### 4.5 Boyce–Codd normal form

BCNF is stricter than 3NF: *every* determinant of a non-trivial dependency must be a superkey, even if the right side is
prime. The exception for prime attributes was not needed for any relation in the table above, because every determinant is
a superkey. This can be verified with attribute closures (X⁺ = all attributes determined by X):

| Relation | Closures of all determinants | BCNF? |
|---|---|---|
| `departments` | {id}⁺ = {name}⁺ = {id, name, created_at} = all attributes | Yes |
| `users` | {id}⁺ = {firebase_uid}⁺ = {email}⁺ = all 7 attributes | Yes, with the null convention |
| `categories` | {id}⁺ = {department_id, name}⁺ = {id, name, department_id} = all attributes | Yes |
| `statuses` | {id}⁺ = {name}⁺ = {sort_order}⁺ = {id, name, sort_order} = all attributes | Yes |
| `complaints` | {id}⁺ = all 8 attributes | Yes |
| `assignments` | {id}⁺ = all 6 attributes | Yes |
| `complaint_updates` | {id}⁺ = all 7 attributes | Yes |

So all seven relations are in BCNF **with respect to the dependencies identified in Section 4.3**. For `users`, the result
depends on the null convention explained above.

### 4.6 Redundancy that normal forms do not cover

Normal forms examine one relation at a time. Two design decisions concern several relations or rows.

**Avoided: the department of a complaint.** `complaints` has no department_id. If it had one, then category_id →
department_id would hold inside `complaints`, which is a transitive dependency (a violation of 3NF). A complaint could also
name a department that does not fit its category. The department is found by a join:

```sql
SELECT c.id, c.title, d.name AS department
FROM complaints c
JOIN categories  k ON k.id = c.category_id
JOIN departments d ON d.id = k.department_id;
```

**Accepted: the current status and the time of the last activity.** This information also follows from the history:

| Stored value | Could be derived from |
|---|---|
| `complaints.status_id` | The newest `new_status_id` in `complaint_updates` |
| `complaints.updated_at` | The newest time in `complaint_updates` and `assignments` |
| `complaint_updates.old_status_id` | The new status of the previous status change of the same complaint |

This does not violate 3NF or BCNF, because no dependency *within* a relation is concerned. It is still **controlled
redundancy**, accepted because lists and dashboards need the current status of every complaint, and each update should be
readable on its own. The application keeps the values consistent by writing the history row and the complaint in **one
transaction**. The database does not enforce this with a constraint.

---

## 5. Conclusion

The CampusConnect database stores the complete life of a help desk complaint in seven relations: `departments`, `users`,
`categories`, `statuses`, `complaints`, `assignments` and `complaint_updates`. The conceptual design consists of seven
entities and twelve binary 1:N relationships. ASSIGNMENT resolves the M:N relationship between complaints and staff, and an
EER specialization describes the three kinds of users. All relationships are implemented as foreign keys with
`ON DELETE RESTRICT`, which protects the history.

Normalization improves the design in practical ways:

| Benefit | Example |
|---|---|
| **Less redundancy** | The name of a department is stored once, however many categories and complaints belong to it |
| **No update anomalies** | Renaming a category changes one row, and all complaints show the new name |
| **No insertion anomalies** | A new department or category can be stored before any complaint exists |
| **No deletion anomalies** | The last complaint of a category could disappear without losing the category |
| **Consistency** | A complaint cannot contradict its category, because its department is derived and not stored |

All seven relations satisfy 1NF, 2NF and 3NF, and also BCNF for the identified dependencies and the stated treatment of
nulls. Where information is repeated on purpose, the reason is documented and the values are changed together in one
transaction. Rules that involve several tables are checked by the application and are listed openly in Section 3.6. The
result is a small and understandable design that is appropriate for the project.

---

## Appendix A. Assumptions and conventions

| # | Assumption | Effect |
|---|---|---|
| 1 | Two nulls count as equal when functional dependencies are tested | Needed for the result for `users` (Sections 4.4 and 4.5) |
| 2 | `full_name` is atomic, because the system never uses its parts | 1NF of `users` |
| 3 | Functional dependencies are taken from declared keys and uniqueness rules, not from existing rows | Section 4.3 |
| 4 | Minimum cardinalities show what the database guarantees; stricter application rules are mentioned separately | Section 2.3 |
| 5 | The relationship names (OWNS, EMPLOYS, …) were chosen for this document; the database stores only foreign keys | Sections 2.3 and 2.4 |

## Appendix B. Sources

**Project files.** `app/models.py` (tables), `migrations/versions/ae85c6eaeb76_create_initial_campusconnect_schema.py`
(migration), `app/seed.py` (initial data), `app/assign.py` and `app/routes/` (application rules),
[database/schema-design.md](../database/schema-design.md) (original design notes). The columns, constraints and indexes in
Section 3 were compared with the catalog of the running PostgreSQL database on 20 December 2026.

**Literature**

- E. F. Codd, "A Relational Model of Data for Large Shared Data Banks", *Communications of the ACM*, 13(6), 1970.
- P. P. Chen, "The Entity-Relationship Model – Toward a Unified View of Data", *ACM Transactions on Database Systems*, 1(1), 1976.
- R. Elmasri and S. B. Navathe, *Fundamentals of Database Systems*, 7th edition, Pearson.
