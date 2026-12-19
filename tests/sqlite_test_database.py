"""
tests/sqlite_test_database.py

Purpose: TEST-ONLY helper. Builds the 7 CampusConnect tables in a temporary
SQLite database that lives only in memory, so tests never touch the real
PostgreSQL database.

The models (app/models.py) contain a few PostgreSQL-only rules. SQLite does
not understand them as written, so this file teaches SQLite equivalents:

    PostgreSQL rule                          SQLite equivalent used in tests
    ---------------------------------------  -------------------------------
    note ~ '[^[:space:]]'   (regex match)    note REGEXP '...' (Python re)
    char_length(btrim(title)) >= 5           Python functions with the
                                             same behaviour
    UNIQUE INDEX ... WHERE unassigned_at     the same partial index
        IS NULL  (postgresql_where)

So the CHECK rules, foreign keys and the "one current assignment" rule are
still enforced in the tests. Nothing here is used by the real application:
only test files import it.
"""

import re

from sqlalchemy import CheckConstraint, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.schema import CreateIndex

from app.extensions import db


# ---------------------------------------------------------------------------
# 1. Translate the PostgreSQL-only parts of the table definitions
#    (these hooks only apply when the SQL is written for SQLite)
# ---------------------------------------------------------------------------
@compiles(CheckConstraint, "sqlite")
def _check_constraint_for_sqlite(constraint, compiler, **kw):
    """PostgreSQL's regex operator "~" is written as REGEXP for SQLite."""
    sql = compiler.visit_check_constraint(constraint, **kw)
    return sql.replace(" ~ ", " REGEXP ")


@compiles(CreateIndex, "sqlite")
def _create_index_for_sqlite(create, compiler, **kw):
    """Keep the WHERE part of PostgreSQL partial indexes (postgresql_where)."""
    sql = compiler.visit_create_index(create, **kw)
    index = create.element
    where = index.dialect_options["postgresql"]["where"]
    if where is not None and index.dialect_options["sqlite"]["where"] is None:
        sql += " WHERE " + compiler.sql_compiler.process(
            where, include_table=False, literal_binds=True
        )
    return sql


# ---------------------------------------------------------------------------
# 2. PostgreSQL functions used by the CHECK rules, written in Python
# ---------------------------------------------------------------------------
def _btrim(value):
    # PostgreSQL btrim(text) removes spaces from both ends.
    return None if value is None else value.strip(" ")


def _char_length(value):
    return None if value is None else len(value)


def _regexp(pattern, value):
    # SQLite calls regexp(pattern, value) for "value REGEXP pattern".
    # Python's re does not know POSIX classes like [:space:], so translate.
    if value is None:
        return None
    python_pattern = pattern.replace("[:space:]", r"\s")
    return re.search(python_pattern, value) is not None


def _set_up_connection(dbapi_connection, _connection_record):
    for name, args, function in (
        ("btrim", 1, _btrim),
        ("char_length", 1, _char_length),
        ("regexp", 2, _regexp),
    ):
        # deterministic=True: SQLite only allows such functions in CHECK rules.
        dbapi_connection.create_function(name, args, function, deterministic=True)
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")  # enforce ON DELETE RESTRICT etc.
    cursor.close()


# ---------------------------------------------------------------------------
# 3. Build the tables
# ---------------------------------------------------------------------------
def build_test_database():
    """Create the 7 tables in the app's in-memory SQLite test database.

    Call inside an app context, right after create_app(), before anything
    else uses the database. Refuses to run on anything but in-memory SQLite.
    """
    engine = db.engine
    if engine.url.drivername != "sqlite" or engine.url.database not in (None, "", ":memory:"):
        raise RuntimeError(
            "build_test_database() only works on an in-memory SQLite database, "
            f"not on {engine.url.drivername!r}."
        )
    event.listen(engine, "connect", _set_up_connection)
    for table in db.metadata.sorted_tables:
        table.create(engine)
