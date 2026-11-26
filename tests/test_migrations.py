"""Upgrading a database created from the ORIGINAL schema keeps its data."""
import sqlite3

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import upgrade

from app import create_app
from app.extensions import db
from config import TestingConfig


def test_upgrade_from_legacy_schema(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{path}")
    app = create_app("testing")
    with app.app_context():
        upgrade(revision="0002_auth_security")
        conn = sqlite3.connect(path)
        conn.executescript("""
            INSERT INTO users (id,name,email,password,role) VALUES
              (1,'A','a@x.test','h','student'),(2,'B','b@x.test','h','student'),
              (3,'T','t@x.test','h','teacher'),(4,'Ad','ad@x.test','h','admin');
            INSERT INTO students (user_id,roll_no,department,semester) VALUES
              (1,'R1','Computer Science',3),(2,'R2','computer science ',3);
            INSERT INTO teachers (user_id,employee_id,department,designation) VALUES (3,'T1','Electronics','Prof');
            INSERT INTO admins (user_id,employee_id,department,designation) VALUES (4,'A1','Admin','Administrator');
            INSERT INTO courses (course_name,course_code,credits) VALUES ('Py','CS101',4),('DS','CS102',3);
            INSERT INTO marks (student_id,course_id,marks) VALUES (1,1,91.5),(1,2,35),(2,1,72);
        """)
        conn.commit()
        conn.close()

        upgrade()

        conn = sqlite3.connect(path)
        assert conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM departments").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(DISTINCT department_id) FROM students").fetchone()[0] == 1
        grades = sorted(r[0] for r in conn.execute("SELECT grade FROM enrollments"))
        assert grades == ["A", "F", "O"]
        assert conn.execute("SELECT COUNT(*) FROM grade_boundaries").fetchone()[0] == 7
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name='marks'").fetchall()
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.close()

        with db.engine.connect() as connection:
            diff = compare_metadata(MigrationContext.configure(connection), db.metadata)
        assert diff == [], diff
