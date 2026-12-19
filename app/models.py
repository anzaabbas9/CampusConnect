"""
app/models.py

Purpose: Defines the 7 CampusConnect database tables as Python classes
(SQLAlchemy models). The design they follow is database/schema-design.md.

    Model             Table
    ---------------   -----------------
    Department        departments
    User              users
    Category          categories
    Status            statuses
    Complaint         complaints
    Assignment        assignments
    ComplaintUpdate   complaint_updates

Rules followed in this file (see the design document for the reasons):
- Every foreign key uses ON DELETE RESTRICT. Nothing is ever deleted
  automatically, so complaint history cannot disappear by accident (D8).
- No relationship uses a delete cascade. One-to-many relationships use
  passive_deletes="all", so SQLAlchemy also never sets a child's foreign key
  to NULL when a parent is deleted. PostgreSQL's RESTRICT decides instead.
- Every constraint and index has an explicit name, so later migrations can
  refer to it.
- Timestamps are TIMESTAMPTZ (DateTime(timezone=True)) with the default
  set by PostgreSQL (server_default = now()).

This file only DESCRIBES the tables. Nothing here creates tables or inserts
rows. That is done later with Flask-Migrate.
"""

from app.extensions import db


# ---------------------------------------------------------------------------
# 1. departments - the university offices that handle complaints
# ---------------------------------------------------------------------------
class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )

    __table_args__ = (
        db.UniqueConstraint("name", name="uq_departments_name"),
    )

    # One department has many categories.
    categories = db.relationship(
        "Category", back_populates="department", passive_deletes="all"
    )
    # One department has many staff users (students and admins have none).
    staff_members = db.relationship(
        "User", back_populates="department", passive_deletes="all"
    )

    def __repr__(self):
        return f"<Department {self.id} {self.name!r}>"


# ---------------------------------------------------------------------------
# 2. users - everyone who uses the system (no password column: Firebase
#    handles passwords)
# ---------------------------------------------------------------------------
class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    firebase_uid = db.Column(db.String(128), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    # Save emails trimmed and in lower case (done by the backend code).
    # The unique index on lower(email) below is the database's safety net.
    email = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False)
    # Required for Staff, must be empty (NULL) for Student and Admin.
    department_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "departments.id",
            ondelete="RESTRICT",
            name="fk_users_department_id_departments",
        ),
        nullable=True,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )

    __table_args__ = (
        db.UniqueConstraint("firebase_uid", name="uq_users_firebase_uid"),
        db.CheckConstraint(
            "role IN ('Student', 'Staff', 'Admin')",
            name="ck_users_role",
        ),
        db.CheckConstraint(
            "(role = 'Staff' AND department_id IS NOT NULL)"
            " OR "
            "(role IN ('Student', 'Admin') AND department_id IS NULL)",
            name="ck_users_role_department",
        ),
        # Case-insensitive unique email: 'Ali@Uni.edu' and 'ali@uni.edu'
        # cannot both exist.
        db.Index("uq_users_email_lower", db.func.lower(email), unique=True),
        # Staff of a department (assignment dropdown, same-department check).
        db.Index("ix_users_department_id", "department_id"),
    )

    department = db.relationship("Department", back_populates="staff_members")

    # Complaints this user submitted (as a Student).
    submitted_complaints = db.relationship(
        "Complaint", back_populates="student", passive_deletes="all"
    )
    # Assignments where this user is the assigned staff member.
    # Two foreign keys point from assignments to users, so foreign_keys
    # says which one each relationship uses.
    assignments = db.relationship(
        "Assignment",
        back_populates="staff",
        foreign_keys="Assignment.staff_id",
        passive_deletes="all",
    )
    # Assignments this user made (as Staff or Admin).
    assignments_made = db.relationship(
        "Assignment",
        back_populates="assigned_by",
        foreign_keys="Assignment.assigned_by_id",
        passive_deletes="all",
    )
    # Complaint updates this user wrote.
    complaint_updates = db.relationship(
        "ComplaintUpdate", back_populates="author", passive_deletes="all"
    )

    def __repr__(self):
        return f"<User {self.id} {self.role} {self.email!r}>"


# ---------------------------------------------------------------------------
# 3. categories - types of complaint; each belongs to one department
# ---------------------------------------------------------------------------
class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    department_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "departments.id",
            ondelete="RESTRICT",
            name="fk_categories_department_id_departments",
        ),
        nullable=False,
    )

    __table_args__ = (
        # A name is unique within its department, not across all departments.
        # department_id comes first, so this index also serves
        # "all categories of a department".
        db.UniqueConstraint(
            "department_id", "name", name="uq_categories_department_id_name"
        ),
    )

    department = db.relationship("Department", back_populates="categories")
    complaints = db.relationship(
        "Complaint", back_populates="category", passive_deletes="all"
    )

    def __repr__(self):
        return f"<Category {self.id} {self.name!r}>"


# ---------------------------------------------------------------------------
# 4. statuses - Open, In Progress, Resolved, Closed
#
# The CHECK rules allow only these four name/order pairs, and UNIQUE stops
# duplicates. They do NOT guarantee that all four rows exist: the app must
# insert and verify them during initialisation (not done in this file).
# Always look a status up by name, never by a hard-coded id.
# ---------------------------------------------------------------------------
class Status(db.Model):
    __tablename__ = "statuses"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), nullable=False)
    sort_order = db.Column(db.SmallInteger, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("name", name="uq_statuses_name"),
        db.UniqueConstraint("sort_order", name="uq_statuses_sort_order"),
        db.CheckConstraint(
            "name IN ('Open', 'In Progress', 'Resolved', 'Closed')",
            name="ck_statuses_name",
        ),
        db.CheckConstraint(
            "(name = 'Open' AND sort_order = 1)"
            " OR (name = 'In Progress' AND sort_order = 2)"
            " OR (name = 'Resolved' AND sort_order = 3)"
            " OR (name = 'Closed' AND sort_order = 4)",
            name="ck_statuses_name_sort_order",
        ),
    )

    # Complaints whose CURRENT status is this one.
    complaints = db.relationship(
        "Complaint", back_populates="status", passive_deletes="all"
    )
    # complaint_updates has two foreign keys to statuses (old and new),
    # so each relationship names its foreign key.
    updates_as_old_status = db.relationship(
        "ComplaintUpdate",
        back_populates="old_status",
        foreign_keys="ComplaintUpdate.old_status_id",
        passive_deletes="all",
    )
    updates_as_new_status = db.relationship(
        "ComplaintUpdate",
        back_populates="new_status",
        foreign_keys="ComplaintUpdate.new_status_id",
        passive_deletes="all",
    )

    def __repr__(self):
        return f"<Status {self.id} {self.name!r}>"


# ---------------------------------------------------------------------------
# 5. complaints - the main table
#
# There is NO department_id here, on purpose (D1): the department is found
# through the category (complaint -> category -> department).
# ---------------------------------------------------------------------------
class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(1000), nullable=False)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_complaints_student_id_users",
        ),
        nullable=False,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "categories.id",
            ondelete="RESTRICT",
            name="fk_complaints_category_id_categories",
        ),
        nullable=False,
    )
    # The CURRENT status. The full history is in complaint_updates (D2).
    status_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "statuses.id",
            ondelete="RESTRICT",
            name="fk_complaints_status_id_statuses",
        ),
        nullable=False,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )
    # Set by the backend, in the same transaction, whenever activity is
    # recorded: progress note, status change, assignment or reassignment (D2).
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )

    __table_args__ = (
        db.CheckConstraint(
            "char_length(btrim(title)) >= 5", name="ck_complaints_title_min_length"
        ),
        db.CheckConstraint(
            "char_length(btrim(description)) >= 20",
            name="ck_complaints_description_min_length",
        ),
        db.Index("ix_complaints_student_id", "student_id"),
        db.Index("ix_complaints_category_id", "category_id"),
        db.Index("ix_complaints_status_id", "status_id"),
    )

    student = db.relationship("User", back_populates="submitted_complaints")
    category = db.relationship("Category", back_populates="complaints")
    status = db.relationship("Status", back_populates="complaints")

    # History collections. No delete cascade, so deleting a complaint can
    # never remove its assignments or updates (PostgreSQL refuses instead).
    assignments = db.relationship(
        "Assignment",
        back_populates="complaint",
        order_by="(Assignment.assigned_at, Assignment.id)",
        passive_deletes="all",
    )
    updates = db.relationship(
        "ComplaintUpdate",
        back_populates="complaint",
        order_by="(ComplaintUpdate.created_at, ComplaintUpdate.id)",
        passive_deletes="all",
    )

    def __repr__(self):
        return f"<Complaint {self.id} {self.title!r}>"


# ---------------------------------------------------------------------------
# 6. assignments - which staff member is responsible for which complaint.
#    Keeps a history: the row with unassigned_at = NULL is the current one.
# ---------------------------------------------------------------------------
class Assignment(db.Model):
    __tablename__ = "assignments"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "complaints.id",
            ondelete="RESTRICT",
            name="fk_assignments_complaint_id_complaints",
        ),
        nullable=False,
    )
    staff_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_assignments_staff_id_users",
        ),
        nullable=False,
    )
    # Optional until the team decides (open decision O3).
    assigned_by_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_assignments_assigned_by_id_users",
        ),
        nullable=True,
    )
    assigned_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )
    # NULL = this is the current assignment.
    unassigned_at = db.Column(db.DateTime(timezone=True), nullable=True)

    __table_args__ = (
        db.CheckConstraint(
            "unassigned_at IS NULL OR unassigned_at >= assigned_at",
            name="ck_assignments_unassigned_after_assigned",
        ),
        # At most ONE current assignment per complaint.
        db.Index(
            "uq_assignments_current_complaint_id",
            "complaint_id",
            unique=True,
            postgresql_where=unassigned_at.is_(None),
        ),
        # "Complaints assigned to me" for staff.
        db.Index("ix_assignments_staff_id", "staff_id"),
        # Assignment history of one complaint, in time order.
        db.Index(
            "ix_assignments_complaint_id_assigned_at", "complaint_id", "assigned_at"
        ),
    )

    complaint = db.relationship("Complaint", back_populates="assignments")
    staff = db.relationship(
        "User", back_populates="assignments", foreign_keys=[staff_id]
    )
    assigned_by = db.relationship(
        "User", back_populates="assignments_made", foreign_keys=[assigned_by_id]
    )

    def __repr__(self):
        return (
            f"<Assignment {self.id} complaint={self.complaint_id} "
            f"staff={self.staff_id}>"
        )


# ---------------------------------------------------------------------------
# 7. complaint_updates - progress notes and status changes over time
# ---------------------------------------------------------------------------
class ComplaintUpdate(db.Model):
    __tablename__ = "complaint_updates"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "complaints.id",
            ondelete="RESTRICT",
            name="fk_complaint_updates_complaint_id_complaints",
        ),
        nullable=False,
    )
    author_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_complaint_updates_author_id_users",
        ),
        nullable=False,
    )
    # NULL or real text. Blank notes are saved as NULL by the backend.
    note = db.Column(db.String(1000), nullable=True)
    old_status_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "statuses.id",
            ondelete="RESTRICT",
            name="fk_complaint_updates_old_status_id_statuses",
        ),
        nullable=True,
    )
    new_status_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "statuses.id",
            ondelete="RESTRICT",
            name="fk_complaint_updates_new_status_id_statuses",
        ),
        nullable=True,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )

    __table_args__ = (
        # A note is NULL or contains at least one non-whitespace character.
        db.CheckConstraint(
            "note IS NULL OR note ~ '[^[:space:]]'",
            name="ck_complaint_updates_note_not_blank",
        ),
        # An update must contain a note, a status change, or both.
        db.CheckConstraint(
            "note IS NOT NULL OR new_status_id IS NOT NULL",
            name="ck_complaint_updates_note_or_status",
        ),
        # If an old status is given, a different new status must be given.
        db.CheckConstraint(
            "old_status_id IS NULL"
            " OR (new_status_id IS NOT NULL AND old_status_id <> new_status_id)",
            name="ck_complaint_updates_status_change",
        ),
        # Update history of one complaint, in time order.
        db.Index(
            "ix_complaint_updates_complaint_id_created_at",
            "complaint_id",
            "created_at",
        ),
    )

    complaint = db.relationship("Complaint", back_populates="updates")
    author = db.relationship("User", back_populates="complaint_updates")
    old_status = db.relationship(
        "Status", back_populates="updates_as_old_status", foreign_keys=[old_status_id]
    )
    new_status = db.relationship(
        "Status", back_populates="updates_as_new_status", foreign_keys=[new_status_id]
    )

    def __repr__(self):
        return f"<ComplaintUpdate {self.id} complaint={self.complaint_id}>"
