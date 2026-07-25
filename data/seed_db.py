"""Create the demo company database (data/company.db).

Deliberately includes PII-looking values (emails, phone numbers) so the
redaction layer has something real to catch in demos.
"""
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "company.db"


def main() -> None:
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.executescript(
        """
        CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, location TEXT);
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY, name TEXT, email TEXT, phone TEXT,
            department_id INTEGER REFERENCES departments(id), role TEXT, hired DATE
        );
        CREATE TABLE assets (
            id INTEGER PRIMARY KEY, tag TEXT, type TEXT, model TEXT,
            assigned_to INTEGER REFERENCES employees(id), purchased DATE
        );
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY, name TEXT, department_id INTEGER,
            status TEXT, budget_keur REAL
        );
        """
    )
    c.executemany("INSERT INTO departments VALUES (?,?,?)", [
        (1, "Engineering", "Nuremberg"), (2, "AI Transformation", "Ludwigshafen"),
        (3, "IT Operations", "Munich"), (4, "Sales", "Berlin"),
    ])
    c.executemany("INSERT INTO employees VALUES (?,?,?,?,?,?,?)", [
        (1, "Anna Schmidt", "anna.schmidt@example.com", "+49 170 1111111", 1, "Senior Engineer", "2021-03-01"),
        (2, "Ben Weber", "ben.weber@example.com", "+49 171 2222222", 2, "AI Specialist", "2023-06-15"),
        (3, "Clara Fischer", "clara.fischer@example.com", "+49 172 3333333", 3, "SysAdmin", "2019-11-20"),
        (4, "David Braun", "david.braun@example.com", "+49 173 4444444", 4, "Account Manager", "2022-01-10"),
        (5, "Elena Hoffmann", "elena.hoffmann@example.com", "+49 174 5555555", 2, "Data Engineer", "2024-02-01"),
    ])
    c.executemany("INSERT INTO assets VALUES (?,?,?,?,?,?)", [
        (1, "LT-1001", "laptop", "ThinkPad X1", 1, "2023-01-15"),
        (2, "LT-1002", "laptop", "MacBook Pro 14", 2, "2023-08-01"),
        (3, "MN-2001", "monitor", "Dell U2723", 1, "2023-01-15"),
        (4, "LT-1003", "laptop", "ThinkPad X1", 5, "2024-02-01"),
    ])
    c.executemany("INSERT INTO projects VALUES (?,?,?,?,?)", [
        (1, "RAG Copilot Rollout", 2, "active", 250.0),
        (2, "Datacenter Migration", 3, "active", 800.0),
        (3, "CRM Modernization", 4, "planned", 400.0),
        (4, "Edge AI Prototype", 1, "completed", 120.0),
    ])
    conn.commit()
    conn.close()
    print(f"Created {DB} with 4 tables.")


if __name__ == "__main__":
    main()
