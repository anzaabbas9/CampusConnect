# CampusConnect – Smart University Help Desk Management System

CampusConnect is a university help desk system built as a DBMS project.
Students can submit complaints (for example IT, hostel, exams, or fee issues),
and university staff can view, assign, and resolve them. Each complaint keeps a
history of complaint updates, all stored in a PostgreSQL database.

> **Status:** The Student Module and the Staff Module are finished. The Admin Module has a dashboard, complaint
> management, staff pages, user management (create, edit, change roles, activate and deactivate), departments and
> categories; reports are still to come.

| Module | What it does | Documentation |
|---|---|---|
| Student | Submit complaints and follow their progress | [student-module-integration.md](docs/student-module-integration.md) |
| Staff | Work on assigned complaints: notes and status changes | [staff-module.md](docs/staff-module.md) |
| Admin | See all complaints, assign them to staff, manage staff, users, departments and categories | [admin-module.md](docs/admin-module.md) |

## Features

- Secure login with Firebase Authentication (an admin creates the accounts; there is no sign-up page)
- Role-based access: Student, Staff, Admin
- Submit, view, and track complaints
- Complaint categories, departments, and statuses
- Assign complaints to staff members
- Complaint updates (progress notes and status changes) on each complaint
- Dashboard showing complaints relevant to each user

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python + Flask |
| Database | PostgreSQL |
| Authentication | Firebase Authentication |
| ORM | Flask-SQLAlchemy |
| Database driver | Psycopg |
| Migrations | Flask-Migrate |
| Token verification | Firebase Admin SDK |

## How It Works

1. The user logs in on the website using **Firebase Authentication**.
2. Firebase gives the browser an **ID token** (proof of who the user is).
3. The browser sends this token with every request to the **Flask** backend.
4. Flask checks the token with the **Firebase Admin SDK**.
5. Flask reads and writes data in **PostgreSQL** through **Flask-SQLAlchemy**.
6. Flask returns the result as JSON, and JavaScript updates the page.

Passwords are handled by Firebase and are never stored in our database.

## Database Design (PostgreSQL)

The tables are:

| # | Table | What it stores |
|---|---|---|
| 1 | `departments` | University departments that handle complaints (e.g. IT, Hostel, Examinations, Accounts) |
| 2 | `users` | Everyone who uses the system (students, staff, admins), linked to their Firebase account |
| 3 | `categories` | Types of complaint that a student can choose from |
| 4 | `statuses` | The possible states of a complaint (e.g. Open, In Progress, Resolved, Closed) |
| 5 | `complaints` | The complaints submitted by students (the main table) |
| 6 | `assignments` | Which staff member is responsible for which complaint |
| 7 | `complaint_updates` | Progress notes and status changes added to a complaint over time |

The columns, keys and relationships are explained, with an ER diagram, in
[database/schema-design.md](database/schema-design.md).

## Project Structure

```
CampusConnect/
├── app/
│   ├── __init__.py          # Creates the Flask app
│   ├── extensions.py        # Database and migration objects
│   ├── models.py            # Database tables (7 tables, see Database Design)
│   ├── firebase_auth.py     # Firebase token verification
│   ├── errors.py            # Error pages and JSON errors
│   ├── security_headers.py  # Security headers for every answer
│   ├── assign.py            # Assigning complaints to staff
│   ├── seed.py              # Starting data (statuses, departments, categories)
│   ├── routes/              # URL handlers (pages + API)
│   ├── templates/           # HTML pages
│   └── static/              # CSS, JavaScript, images
├── database/                # Database design and ER diagram
├── docs/                    # One document per module
├── migrations/              # Database migrations (Flask-Migrate)
├── tests/                   # Automated tests (pytest)
├── config.py                # App settings (read from .env)
├── run.py                   # Starts the server
├── requirements.txt         # Python packages
├── .env.example             # Template for environment settings
└── README.md
```

## Setup

You need Python, PostgreSQL and a Firebase project. Run these commands in PowerShell, in the project folder.

1. Install the packages:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Create an empty PostgreSQL database called `campusconnect`.
3. Copy `.env.example` to `.env` and fill in your own values. The Firebase steps are in
   [student-module-integration.md](docs/student-module-integration.md), Part F.
4. Create the tables and the starting data:

   ```powershell
   .venv\Scripts\python.exe -m flask --app run.py db upgrade
   .venv\Scripts\python.exe -m flask --app run.py seed-statuses
   .venv\Scripts\python.exe -m flask --app run.py seed-initial-data
   ```

5. Add the first admin by hand: [admin-module.md](docs/admin-module.md), Section 1. The admin then creates the students
   and staff on the website.
6. Start the application and open `http://localhost:5000/login`:

   ```powershell
   .venv\Scripts\python.exe run.py
   ```

### Settings for a demo

- Set `FLASK_DEBUG=0` in `.env` and restart the server. With `1`, an error page shows program code and internal details.
  Use `1` only on your own computer while you change the code.
- The login needs an **internet connection** (Firebase). Without it, the pages say that the login service cannot be
  reached.
- `python run.py` is a development server and answers only on your own computer. Before CampusConnect goes online, it
  needs HTTPS, a production web server, and a PostgreSQL user that has only the rights the app needs.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest
```

The tests use a temporary database and a simulated Firebase. They never change real data.

## Security Notes

- Never commit `.env` or Firebase service account JSON files.
- Copy `.env.example` to `.env` and fill in your own values locally.
- The browser loads scripts only from this site and from Firebase (`app/security_headers.py`). Keep scripts and styles
  in files under `app/static/`; code written directly in a page is blocked.
