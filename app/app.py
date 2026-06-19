#!/usr/bin/env python3
import html
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
DB_PATH = Path(os.environ.get("CLOUDDESK_DB", DATA_DIR / "clouddesk.sqlite3"))
STATIC_DIR = BASE_DIR / "static"
HOST = os.environ.get("CLOUDDESK_HOST", "0.0.0.0")
PORT = int(os.environ.get("CLOUDDESK_PORT", "8080"))
DB_ENGINE = os.environ.get("CLOUDDESK_DB_ENGINE", "sqlite").lower()
SESSION_DAYS = int(os.environ.get("CLOUDDESK_SESSION_DAYS", "1"))
COOKIE_SECURE = os.environ.get("CLOUDDESK_COOKIE_SECURE", "false").lower() == "true"
DEMO_PASSWORD = os.environ.get("CLOUDDESK_DEMO_PASSWORD", "CloudDesk@123")

ROLES = {
    "ADMIN": "Administrator",
    "MANAGER": "Manager",
    "STAFF": "Operations Staff",
    "EXECUTIVE": "Executive",
}

ROLE_PERMISSIONS = {
    "ADMIN": {"dashboard", "tickets", "workflows", "reports", "monitoring", "users", "executive"},
    "MANAGER": {"dashboard", "tickets", "workflows", "reports", "monitoring", "executive"},
    "STAFF": {"dashboard", "tickets", "workflows", "monitoring"},
    "EXECUTIVE": {"dashboard", "reports", "executive", "monitoring"},
}


class DatabaseConnection:
    def __init__(self):
        if DB_ENGINE == "mysql":
            try:
                import pymysql
                from pymysql.cursors import DictCursor
            except ImportError as exc:
                raise RuntimeError("Install requirements.txt to use CLOUDDESK_DB_ENGINE=mysql") from exc
            self.engine = "mysql"
            self.conn = pymysql.connect(
                host=os.environ.get("CLOUDDESK_MYSQL_HOST", "127.0.0.1"),
                port=int(os.environ.get("CLOUDDESK_MYSQL_PORT", "3306")),
                user=os.environ.get("CLOUDDESK_MYSQL_USER", "clouddesk_app"),
                password=os.environ.get("CLOUDDESK_MYSQL_PASSWORD", "appStrongPassword"),
                database=os.environ.get("CLOUDDESK_MYSQL_DATABASE", "clouddesk_itsm"),
                cursorclass=DictCursor,
                autocommit=False,
            )
        else:
            self.engine = "sqlite"
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(DB_PATH)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.conn.rollback()
        self.conn.close()

    def execute(self, sql, params=()):
        if self.engine == "mysql":
            cursor = self.conn.cursor()
            cursor.execute(sql.replace("?", "%s"), params)
            return cursor
        return self.conn.execute(sql, params)

    def executescript(self, script):
        if self.engine == "mysql":
            cursor = self.conn.cursor()
            for statement in script.split(";"):
                statement = statement.strip()
                if statement:
                    cursor.execute(statement)
            return cursor
        return self.conn.executescript(script)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()


def db_connect():
    return DatabaseConnection()


def run_script(conn, script_path):
    with open(script_path, "r", encoding="utf-8") as f:
        conn.executescript(f.read())


def ensure_sqlite_column(conn, table, column, ddl):
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def init_db():
    first_run = DB_ENGINE == "sqlite" and not DB_PATH.exists()
    with db_connect() as conn:
        if DB_ENGINE == "mysql":
            run_script(conn, PROJECT_DIR / "database" / "mysql-schema.sql")
        else:
            run_script(conn, PROJECT_DIR / "database" / "schema.sql")
            ensure_sqlite_column(conn, "users", "password_hash", "password_hash TEXT")
            ensure_sqlite_column(conn, "tickets", "reopened_count", "reopened_count INTEGER NOT NULL DEFAULT 0")
        count = conn.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]
        if DB_ENGINE == "sqlite" and (first_run or count == 0):
            run_script(conn, PROJECT_DIR / "database" / "seed.sql")
        ensure_demo_passwords(conn)
        conn.commit()


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    iterations = 120_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_password(password, stored_hash):
    if not stored_hash:
        return False
    try:
        algorithm, iterations, salt, expected = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations)).hex()
    return hmac.compare_digest(digest, expected)


def ensure_demo_passwords(conn):
    password_hash = hash_password(DEMO_PASSWORD)
    conn.execute(
        """
        UPDATE users
        SET password_hash = ?
        WHERE password_hash IS NULL OR password_hash = ''
        """,
        (password_hash,),
    )


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def status_class(status):
    return {
        "OPEN": "status-open",
        "IN_PROGRESS": "status-progress",
        "PENDING_APPROVAL": "status-pending",
        "RESOLVED": "status-resolved",
        "CLOSED": "status-closed",
    }.get(status, "status-open")


def priority_class(priority):
    return {
        "LOW": "priority-low",
        "MEDIUM": "priority-medium",
        "HIGH": "priority-high",
        "CRITICAL": "priority-critical",
    }.get(priority, "priority-medium")


def query_all(sql, params=()):
    with db_connect() as conn:
        return conn.execute(sql, params).fetchall()


def query_one(sql, params=()):
    with db_connect() as conn:
        return conn.execute(sql, params).fetchone()


def execute(sql, params=()):
    with db_connect() as conn:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid


def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(UTC) + timedelta(days=SESSION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires_at, datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")),
    )
    return token


def delete_session(token):
    if token:
        execute("DELETE FROM sessions WHERE token = ?", (token,))


def session_cookie_header(token):
    secure = "; Secure" if COOKIE_SECURE else ""
    return f"session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_DAYS * 86400}{secure}"


def expired_cookie_header():
    secure = "; Secure" if COOKIE_SECURE else ""
    return f"session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}"


def authenticate(email, password):
    user = query_one("SELECT * FROM users WHERE email = ?", (email.strip().lower(),))
    if user and verify_password(password, user["password_hash"]):
        return user
    return None


def get_user_by_session(token):
    if not token:
        return None
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        user = conn.execute(
            """
            SELECT u.*
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        conn.commit()
        return user


def get_metrics():
    totals = query_one(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status IN ('OPEN','IN_PROGRESS','PENDING_APPROVAL') THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN priority = 'CRITICAL' AND status != 'CLOSED' THEN 1 ELSE 0 END) AS critical,
            SUM(CASE WHEN status = 'PENDING_APPROVAL' THEN 1 ELSE 0 END) AS approvals
        FROM tickets
        """
    )
    sla = query_one("SELECT ROUND(AVG(sla_met) * 100, 1) AS value FROM tickets")["value"] or 0
    avg_resolve = query_one(
        """
        SELECT ROUND(AVG(resolution_hours), 1) AS value
        FROM tickets
        WHERE resolution_hours IS NOT NULL
        """
    )["value"] or 0
    infra = query_one(
        """
        SELECT cpu_percent, memory_percent, storage_percent, availability_percent
        FROM infrastructure_metrics
        ORDER BY captured_at DESC
        LIMIT 1
        """
    )
    return {
        "total": totals["total"] or 0,
        "active": totals["active"] or 0,
        "critical": totals["critical"] or 0,
        "approvals": totals["approvals"] or 0,
        "sla": sla,
        "avg_resolve": avg_resolve,
        "cpu": infra["cpu_percent"] if infra else 0,
        "memory": infra["memory_percent"] if infra else 0,
        "storage": infra["storage_percent"] if infra else 0,
        "availability": infra["availability_percent"] if infra else 0,
    }


def nav(role, current):
    entries = [
        ("dashboard", "/", "Dashboard"),
        ("tickets", "/tickets", "Tickets"),
        ("workflows", "/workflows", "Workflows"),
        ("reports", "/reports", "Reports"),
        ("monitoring", "/monitoring", "Monitoring"),
        ("users", "/users", "Users"),
        ("executive", "/executive", "Executive"),
    ]
    allowed = ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["STAFF"])
    links = []
    for key, href, label in entries:
        if key in allowed:
            active = " active" if current == key else ""
            links.append(f'<a class="nav-link{active}" href="{href}">{label}</a>')
    return "\n".join(links)


def layout(title, role, current, content, user=None):
    user_name = user["name"] if user else "Signed out"
    user_email = user["email"] if user else ""
    new_ticket_action = ""
    if "tickets" in ROLE_PERMISSIONS.get(role, set()):
        new_ticket_action = '<a class="button" href="/tickets/new">New Ticket</a>'
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)} - CloudDesk</title>
  <link rel="stylesheet" href="/static/styles.css">
</head>
<body>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-mark">CD</div>
      <div>
        <div class="brand-name">CloudDesk</div>
        <div class="brand-subtitle">ITSM Cloud</div>
      </div>
    </div>
    <nav>{nav(role, current)}</nav>
    <div class="role-card">
      <span>Signed in</span>
      <strong>{esc(user_name)}</strong>
      <em>{esc(user_email)}</em>
      <small>{esc(ROLES.get(role, role))}</small>
      <a class="role-option selected" href="/logout">Logout</a>
    </div>
  </aside>
  <main class="page">
    <header class="topbar">
      <div>
        <h1>{esc(title)}</h1>
        <p>Enterprise ITSM operations, approvals, analytics, monitoring, and audit records.</p>
      </div>
      <div class="top-actions">
        <a class="button secondary" href="/api/metrics">API</a>
        {new_ticket_action}
      </div>
    </header>
    {content}
  </main>
</body>
</html>"""


def metric_card(label, value, detail):
    return f"""
    <section class="metric-card">
      <span>{esc(label)}</span>
      <strong>{esc(value)}</strong>
      <p>{esc(detail)}</p>
    </section>
    """


def progress(label, value):
    value = float(value or 0)
    return f"""
    <div class="progress-row">
      <div><span>{esc(label)}</span><strong>{value:.1f}%</strong></div>
      <div class="progress-track"><i style="width:{min(max(value, 0), 100)}%"></i></div>
    </div>
    """


def dashboard(role, user=None):
    m = get_metrics()
    by_status = query_all("SELECT status, COUNT(*) AS total FROM tickets GROUP BY status ORDER BY total DESC")
    recent = query_all(
        """
        SELECT t.id, t.title, t.priority, t.status, u.name AS owner, t.updated_at
        FROM tickets t
        LEFT JOIN users u ON u.id = t.assigned_to
        ORDER BY t.updated_at DESC
        LIMIT 6
        """
    )
    status_rows = "".join(
        f"""
        <tr>
          <td><span class="pill {status_class(row['status'])}">{esc(row['status'].replace('_', ' '))}</span></td>
          <td>{row['total']}</td>
        </tr>
        """
        for row in by_status
    )
    recent_rows = "".join(
        f"""
        <tr>
          <td><a href="/tickets?id={row['id']}">#{row['id']} {esc(row['title'])}</a></td>
          <td><span class="pill {priority_class(row['priority'])}">{esc(row['priority'])}</span></td>
          <td><span class="pill {status_class(row['status'])}">{esc(row['status'].replace('_', ' '))}</span></td>
          <td>{esc(row['owner'] or 'Unassigned')}</td>
        </tr>
        """
        for row in recent
    )
    content = f"""
    <section class="metrics-grid">
      {metric_card("Total Tickets", m["total"], "All operational records")}
      {metric_card("Active Work", m["active"], "Open, in progress, pending")}
      {metric_card("Critical Incidents", m["critical"], "Requires rapid response")}
      {metric_card("SLA Compliance", f'{m["sla"]}%', "Average across tickets")}
    </section>

    <section class="split-grid">
      <div class="panel">
        <div class="panel-header"><h2>Operational Health</h2><span>Live platform metrics</span></div>
        {progress("CPU utilization", m["cpu"])}
        {progress("Memory consumption", m["memory"])}
        {progress("Storage usage", m["storage"])}
        {progress("Availability", m["availability"])}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Ticket Distribution</h2><span>Current workload</span></div>
        <table><tbody>{status_rows}</tbody></table>
      </div>
    </section>

    <section class="panel">
      <div class="panel-header"><h2>Recent ITSM Records</h2><span>Audit-ready operational queue</span></div>
      <table>
        <thead><tr><th>Ticket</th><th>Priority</th><th>Status</th><th>Owner</th></tr></thead>
        <tbody>{recent_rows}</tbody>
      </table>
    </section>
    """
    return layout("Operational Dashboard", role, "dashboard", content, user)


def tickets_page(role, user=None, message=""):
    if "tickets" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    tickets = query_all(
        """
        SELECT t.*, creator.name AS creator_name, owner.name AS owner_name
        FROM tickets t
        JOIN users creator ON creator.id = t.created_by
        LEFT JOIN users owner ON owner.id = t.assigned_to
        ORDER BY
          CASE t.priority WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END,
          t.updated_at DESC
        """
    )
    rows = "".join(
        f"""
        <tr>
          <td><strong>#{row['id']}</strong></td>
          <td>
            <a href="/tickets?id={row['id']}">{esc(row['title'])}</a>
            <small>{esc(row['department'])} / {esc(row['category'])}</small>
          </td>
          <td><span class="pill {priority_class(row['priority'])}">{esc(row['priority'])}</span></td>
          <td><span class="pill {status_class(row['status'])}">{esc(row['status'].replace('_', ' '))}</span></td>
          <td>{esc(row['owner_name'] or 'Unassigned')}</td>
          <td>{esc(row['created_at'][:10])}</td>
        </tr>
        """
        for row in tickets
    )
    notice = f'<div class="notice">{esc(message)}</div>' if message else ""
    content = f"""
    {notice}
    <section class="panel">
      <div class="panel-header">
        <h2>Ticket Operations</h2>
        <a class="button" href="/tickets/new">Create Ticket</a>
      </div>
      <table>
        <thead><tr><th>ID</th><th>Issue</th><th>Priority</th><th>Status</th><th>Owner</th><th>Created</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    """
    return layout("Ticket Management", role, "tickets", content, user)


def new_ticket_page(role, user=None):
    if "tickets" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    users = query_all("SELECT id, name, role FROM users WHERE role IN ('ADMIN','MANAGER','STAFF') ORDER BY name")
    options = "".join(f'<option value="{row["id"]}">{esc(row["name"])} ({esc(row["role"])})</option>' for row in users)
    content = f"""
    <section class="panel form-panel">
      <div class="panel-header"><h2>Create ITSM Ticket</h2><span>Database-backed operational record</span></div>
      <form method="post" action="/tickets/create" class="form-grid">
        <label>Title<input name="title" required maxlength="200"></label>
        <label>Department<input name="department" required value="Infrastructure"></label>
        <label>Category<input name="category" required value="Incident"></label>
        <label>Priority
          <select name="priority">
            <option>LOW</option><option>MEDIUM</option><option>HIGH</option><option>CRITICAL</option>
          </select>
        </label>
        <label>Assign To
          <select name="assigned_to">{options}</select>
        </label>
        <label class="full">Description<textarea name="description" rows="5" required></textarea></label>
        <div class="form-actions full">
          <a class="button secondary" href="/tickets">Cancel</a>
          <button class="button" type="submit">Create Ticket</button>
        </div>
      </form>
    </section>
    """
    return layout("New Ticket", role, "tickets", content, user)


def workflows(role, user=None):
    if "workflows" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    approvals = query_all(
        """
        SELECT a.*, t.title, u.name AS approver
        FROM workflow_approvals a
        JOIN tickets t ON t.id = a.ticket_id
        JOIN users u ON u.id = a.approver_id
        ORDER BY a.created_at DESC
        """
    )
    rows = "".join(
        f"""
        <tr>
          <td>#{row['ticket_id']} {esc(row['title'])}</td>
          <td>{esc(row['approver'])}</td>
          <td><span class="pill {status_class('PENDING_APPROVAL' if row['approval_status'] == 'PENDING' else 'RESOLVED')}">{esc(row['approval_status'])}</span></td>
          <td>{esc(row['comments'])}</td>
          <td>{workflow_actions(row, role)}</td>
        </tr>
        """
        for row in approvals
    )
    content = f"""
    <section class="workflow-strip">
      <div>Created</div><div>Assigned</div><div>In Progress</div><div>Approval</div><div>Resolved</div><div>Closed</div>
    </section>
    <section class="panel">
      <div class="panel-header"><h2>Approval Chain</h2><span>Manager and admin workflow control</span></div>
      <table>
        <thead><tr><th>Ticket</th><th>Approver</th><th>Status</th><th>Comments</th><th>Action</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    """
    return layout("Workflow Management", role, "workflows", content, user)


def workflow_actions(row, role):
    if role not in {"ADMIN", "MANAGER"} or row["approval_status"] != "PENDING":
        return '<span class="muted">No action</span>'
    return f"""
    <form method="post" action="/workflows/update" class="inline-actions">
      <input type="hidden" name="approval_id" value="{row['id']}">
      <button class="button compact" name="decision" value="APPROVED" type="submit">Approve</button>
      <button class="button compact danger" name="decision" value="REJECTED" type="submit">Reject</button>
    </form>
    """


def reports(role, user=None):
    if "reports" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    priority = query_all("SELECT priority, COUNT(*) AS total FROM tickets GROUP BY priority")
    department = query_all("SELECT department, COUNT(*) AS total FROM tickets GROUP BY department ORDER BY total DESC")
    status = query_all("SELECT status, COUNT(*) AS total FROM tickets GROUP BY status ORDER BY total DESC")
    sla_by_department = query_all(
        """
        SELECT department, ROUND(AVG(sla_met) * 100, 1) AS sla
        FROM tickets
        GROUP BY department
        ORDER BY sla ASC, department
        """
    )
    staff_workload = query_all(
        """
        SELECT u.name, COUNT(t.id) AS total
        FROM users u
        LEFT JOIN tickets t ON t.assigned_to = u.id AND t.status NOT IN ('CLOSED','RESOLVED')
        WHERE u.role IN ('ADMIN','MANAGER','STAFF')
        GROUP BY u.id, u.name
        ORDER BY total DESC, u.name
        """
    )
    monthly_trend = query_all(
        """
        SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS total
        FROM tickets
        GROUP BY substr(created_at, 1, 7)
        ORDER BY month
        """
    )
    mttr = query_one("SELECT ROUND(AVG(resolution_hours), 1) AS hours FROM tickets WHERE resolution_hours IS NOT NULL")["hours"] or 0
    reopened = query_one("SELECT SUM(reopened_count) AS total FROM tickets")["total"] or 0
    max_priority = max([row["total"] for row in priority] or [1])
    max_department = max([row["total"] for row in department] or [1])
    max_status = max([row["total"] for row in status] or [1])
    max_workload = max([row["total"] for row in staff_workload] or [1])
    max_trend = max([row["total"] for row in monthly_trend] or [1])
    priority_bars = "".join(bar(row["priority"], row["total"], max_priority, priority_class(row["priority"])) for row in priority)
    department_bars = "".join(bar(row["department"], row["total"], max_department, "bar-blue") for row in department)
    status_bars = "".join(bar(row["status"].replace("_", " "), row["total"], max_status, status_class(row["status"])) for row in status)
    workload_bars = "".join(bar(row["name"], row["total"], max_workload, "bar-blue") for row in staff_workload)
    trend_bars = "".join(bar(row["month"], row["total"], max_trend, "bar-blue") for row in monthly_trend)
    sla_rows = "".join(f"<tr><td>{esc(row['department'])}</td><td>{row['sla']}%</td></tr>" for row in sla_by_department)
    content = f"""
    <section class="metrics-grid">
      {metric_card("MTTR", f"{mttr} hrs", "Mean time to resolve")}
      {metric_card("Reopened Tickets", reopened, "Quality and recurrence signal")}
      {metric_card("Report Types", "6", "Status, SLA, trends, workload")}
      {metric_card("Analytics Source", "SQLite/MySQL", "Database-backed records")}
    </section>
    <section class="split-grid">
      <div class="panel">
        <div class="panel-header"><h2>Tickets By Priority</h2><span>Incident severity analytics</span></div>
        {priority_bars}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Department Workload</h2><span>Operational demand by team</span></div>
        {department_bars}
      </div>
    </section>
    <section class="split-grid">
      <div class="panel">
        <div class="panel-header"><h2>Tickets By Status</h2><span>Operational queue health</span></div>
        {status_bars}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Staff Workload</h2><span>Active assignments</span></div>
        {workload_bars}
      </div>
    </section>
    <section class="split-grid">
      <div class="panel">
        <div class="panel-header"><h2>Monthly Incident Trend</h2><span>Volume over time</span></div>
        {trend_bars}
      </div>
      <div class="panel">
        <div class="panel-header"><h2>SLA By Department</h2><span>Lowest SLA first</span></div>
        <table><thead><tr><th>Department</th><th>SLA</th></tr></thead><tbody>{sla_rows}</tbody></table>
      </div>
    </section>
    <section class="panel">
      <div class="panel-header"><h2>Reporting Queries</h2><span>Use these outputs in screenshots</span></div>
      <pre>SELECT priority, status, COUNT(*) AS total
FROM tickets
GROUP BY priority, status
ORDER BY priority, status;</pre>
    </section>
    """
    return layout("Reporting Analytics", role, "reports", content, user)


def bar(label, value, max_value, klass):
    width = 100 if max_value == 0 else (value / max_value) * 100
    return f"""
    <div class="bar-row">
      <div><span>{esc(label)}</span><strong>{value}</strong></div>
      <div class="bar-track"><i class="{klass}" style="width:{width}%"></i></div>
    </div>
    """


def login_page(error=""):
    error_html = f'<div class="notice error">{esc(error)}</div>' if error else ""
    demo_rows = "".join(
        f"<tr><td>{esc(label)}</td><td>{esc(email)}</td><td><code>{esc(DEMO_PASSWORD)}</code></td></tr>"
        for label, email in [
            ("Admin", "admin@clouddesk.local"),
            ("Manager", "manager@clouddesk.local"),
            ("Staff", "staff@clouddesk.local"),
            ("Executive", "executive@clouddesk.local"),
        ]
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Login - CloudDesk</title>
  <link rel="stylesheet" href="/static/styles.css">
</head>
<body class="login-body">
  <main class="login-shell">
    <section class="panel login-panel">
      <div class="brand login-brand">
        <div class="brand-mark">CD</div>
        <div>
          <div class="brand-name">CloudDesk</div>
          <div class="brand-subtitle">ITSM Cloud</div>
        </div>
      </div>
      <h1>Sign in</h1>
      <p>Use a demo account to view role-based dashboards and workflows.</p>
      {error_html}
      <form method="post" action="/login" class="form-grid one-column">
        <label>Email<input name="email" type="email" required autofocus value="admin@clouddesk.local"></label>
        <label>Password<input name="password" type="password" required value="{esc(DEMO_PASSWORD)}"></label>
        <button class="button full" type="submit">Login</button>
      </form>
    </section>
    <section class="panel login-panel">
      <div class="panel-header"><h2>Demo Credentials</h2><span>For screenshots</span></div>
      <table>
        <thead><tr><th>Role</th><th>Email</th><th>Password</th></tr></thead>
        <tbody>{demo_rows}</tbody>
      </table>
    </section>
  </main>
</body>
</html>"""


def monitoring(role, user=None):
    if "monitoring" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    metrics = query_all("SELECT * FROM infrastructure_metrics ORDER BY captured_at DESC LIMIT 8")
    rows = "".join(
        f"""
        <tr>
          <td>{esc(row['captured_at'])}</td>
          <td>{row['cpu_percent']}%</td>
          <td>{row['memory_percent']}%</td>
          <td>{row['storage_percent']}%</td>
          <td>{row['availability_percent']}%</td>
        </tr>
        """
        for row in metrics
    )
    content = f"""
    <section class="metrics-grid">
      {metric_card("CPU Alarm", "Normal", "Threshold: 70%")}
      {metric_card("Memory Alarm", "Watch", "Threshold: 80%")}
      {metric_card("Disk Alarm", "Normal", "Threshold: 80%")}
      {metric_card("Backup Status", "Healthy", "Last backup within RPO")}
    </section>
    <section class="panel">
      <div class="panel-header"><h2>Infrastructure Metrics</h2><span>CloudWatch-style platform telemetry</span></div>
      <table>
        <thead><tr><th>Captured</th><th>CPU</th><th>Memory</th><th>Storage</th><th>Availability</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    """
    return layout("Monitoring Dashboard", role, "monitoring", content, user)


def users(role, user=None):
    if "users" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    all_users = query_all("SELECT * FROM users ORDER BY role, name")
    rows = "".join(
        f"""
        <tr>
          <td>{esc(row['name'])}</td>
          <td>{esc(row['email'])}</td>
          <td><span class="pill role-pill">{esc(row['role'])}</span></td>
          <td>{esc(row['created_at'][:10])}</td>
        </tr>
        """
        for row in all_users
    )
    content = f"""
    <section class="panel">
      <div class="panel-header"><h2>Role-Based Access Control</h2><span>Administrative user registry</span></div>
      <table>
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Created</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    """
    return layout("User Access Control", role, "users", content, user)


def executive(role, user=None):
    if "executive" not in ROLE_PERMISSIONS.get(role, set()):
        return denied(role, user)
    m = get_metrics()
    costs = query_all("SELECT service, tier, monthly_cost_usd FROM cost_estimates ORDER BY monthly_cost_usd DESC")
    department = query_all("SELECT department, COUNT(*) AS total FROM tickets GROUP BY department ORDER BY total DESC LIMIT 5")
    backup = latest_backup_status()
    rows = "".join(
        f"<tr><td>{esc(row['service'])}</td><td>{esc(row['tier'])}</td><td>${row['monthly_cost_usd']:.2f}</td></tr>"
        for row in costs
    )
    dept_rows = "".join(f"<tr><td>{esc(row['department'])}</td><td>{row['total']}</td></tr>" for row in department)
    total = sum(row["monthly_cost_usd"] for row in costs)
    content = f"""
    <section class="metrics-grid">
      {metric_card("Availability", f'{m["availability"]}%', "Primary region service level")}
      {metric_card("SLA Compliance", f'{m["sla"]}%', "Business performance")}
      {metric_card("Critical Incidents", m["critical"], "Open critical workload")}
      {metric_card("Monthly Estimate", f'${total:.2f}', "Demo infrastructure profile")}
    </section>
    <section class="metrics-grid">
      {metric_card("Avg Resolution", f'{m["avg_resolve"]} hrs', "Closed ticket mean")}
      {metric_card("Backup Status", backup["status"], backup["detail"])}
      {metric_card("RPO Target", "24 hrs", "Demo backup objective")}
      {metric_card("RTO Target", "4 hrs", "Demo restore objective")}
    </section>
    <section class="split-grid">
      <div class="panel">
        <div class="panel-header"><h2>Department Volume</h2><span>Top operational demand</span></div>
        <table>
          <thead><tr><th>Department</th><th>Tickets</th></tr></thead>
          <tbody>{dept_rows}</tbody>
        </table>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>DR Readiness</h2><span>Evidence for viva</span></div>
        <table>
          <tbody>
            <tr><td>Database backup</td><td>{esc(backup["status"])}</td></tr>
            <tr><td>S3 backup path</td><td>Configured by <code>CLOUDDESK_BACKUP_BUCKET</code></td></tr>
            <tr><td>Recovery objective</td><td>RPO 24 hrs / RTO 4 hrs</td></tr>
          </tbody>
        </table>
      </div>
    </section>
    <section class="panel">
      <div class="panel-header"><h2>Infrastructure Cost Summary</h2><span>Pricing calculator planning baseline</span></div>
      <table>
        <thead><tr><th>Service</th><th>Tier</th><th>Monthly Cost</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    """
    return layout("Executive Portal", role, "executive", content, user)


def denied(role, user=None):
    content = """
    <section class="panel empty-state">
      <h2>Access Restricted</h2>
      <p>Your current role does not have permission for this module.</p>
      <a class="button" href="/">Return to dashboard</a>
    </section>
    """
    return layout("Access Restricted", role, "dashboard", content, user)


def static_file(path):
    static_root = STATIC_DIR.resolve()
    file_path = (STATIC_DIR / path).resolve()
    if static_root not in file_path.parents or not file_path.exists() or not file_path.is_file():
        return 404, "text/plain", b"Not found"
    content_type = "text/css" if file_path.suffix == ".css" else "application/octet-stream"
    return 200, content_type, file_path.read_bytes()


def create_ticket(form, role):
    title = form.get("title", [""])[0].strip()
    description = form.get("description", [""])[0].strip()
    department = form.get("department", ["Infrastructure"])[0].strip()
    category = form.get("category", ["Incident"])[0].strip()
    priority = form.get("priority", ["MEDIUM"])[0]
    assigned_to_raw = form.get("assigned_to", ["3"])[0]
    if not title or not description:
        raise ValueError("Title and description are required")
    if priority not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
        raise ValueError("Invalid priority")
    try:
        assigned_to = int(assigned_to_raw)
    except ValueError as exc:
        raise ValueError("Invalid assignee") from exc
    assignee = query_one("SELECT id FROM users WHERE id = ? AND role IN ('ADMIN','MANAGER','STAFF')", (assigned_to,))
    if not assignee:
        raise ValueError("Assignee does not exist")
    created_by = 1 if role == "ADMIN" else 2 if role == "MANAGER" else 3
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    ticket_id = execute(
        """
        INSERT INTO tickets
        (title, description, priority, status, assigned_to, created_by, department, category, sla_met, created_at, updated_at)
        VALUES (?, ?, ?, 'OPEN', ?, ?, ?, ?, 1, ?, ?)
        """,
        (title, description, priority, assigned_to, created_by, department, category, now, now),
    )
    execute(
        """
        INSERT INTO audit_logs (user_id, action, entity_type, entity_id, created_at)
        VALUES (?, ?, 'ticket', ?, ?)
        """,
        (created_by, f"Created ticket: {title}", ticket_id, now),
    )


def update_workflow(form, user):
    decision = form.get("decision", [""])[0]
    if decision not in {"APPROVED", "REJECTED"}:
        raise ValueError("Invalid workflow decision")
    try:
        approval_id = int(form.get("approval_id", [""])[0])
    except ValueError as exc:
        raise ValueError("Invalid approval") from exc
    approval = query_one("SELECT * FROM workflow_approvals WHERE id = ?", (approval_id,))
    if not approval:
        raise ValueError("Approval not found")
    if approval["approval_status"] != "PENDING":
        raise ValueError("Approval is already completed")
    next_ticket_status = "IN_PROGRESS" if decision == "APPROVED" else "OPEN"
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as conn:
        conn.execute(
            """
            UPDATE workflow_approvals
            SET approval_status = ?, comments = ?
            WHERE id = ?
            """,
            (decision, f"{decision.title()} by {user['name']}", approval_id),
        )
        conn.execute(
            """
            UPDATE tickets
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (next_ticket_status, now, approval["ticket_id"]),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (user_id, action, entity_type, entity_id, created_at)
            VALUES (?, ?, 'workflow_approval', ?, ?)
            """,
            (user["id"], f"{decision.title()} workflow approval", approval_id, now),
        )
        conn.commit()


def health_payload():
    required_tables = {"users", "sessions", "tickets", "workflow_approvals", "audit_logs", "infrastructure_metrics", "cost_estimates"}
    try:
        with db_connect() as conn:
            if DB_ENGINE == "mysql":
                rows = conn.execute("SHOW TABLES").fetchall()
                tables = {next(iter(row.values())) for row in rows}
            else:
                rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                tables = {row["name"] for row in rows}
            missing = sorted(required_tables - tables)
            conn.execute("SELECT COUNT(*) FROM users").fetchone()
        if missing:
            return 503, {"status": "unhealthy", "service": "clouddesk", "missing_tables": missing}
        return 200, {"status": "healthy", "service": "clouddesk", "database": DB_ENGINE}
    except Exception as exc:
        return 503, {"status": "unhealthy", "service": "clouddesk", "database": str(exc)}


def latest_backup_status():
    backup_dirs = [PROJECT_DIR / "backups", Path("/opt/clouddesk/backups")]
    candidates = []
    for backup_dir in backup_dirs:
        if backup_dir.exists():
            candidates.extend(backup_dir.glob("*.gz"))
            candidates.extend(backup_dir.glob("*.db"))
            candidates.extend(backup_dir.glob("*.sql"))
    if not candidates:
        return {"status": "Pending", "detail": "Run backup script for evidence"}
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    age_hours = (datetime.now().timestamp() - latest.stat().st_mtime) / 3600
    if age_hours <= 24:
        return {"status": "Healthy", "detail": f"Last backup {age_hours:.1f} hours ago"}
    return {"status": "Review", "detail": f"Last backup {age_hours:.1f} hours ago"}


class CloudDeskHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}")

    def session_token(self):
        header = self.headers.get("Cookie", "")
        jar = cookies.SimpleCookie(header)
        session = jar.get("session")
        return session.value if session else ""

    def current_user(self):
        return get_user_by_session(self.session_token())

    def send_html(self, body, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_head_response(self, status=200, content_type="text/html; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def redirect(self, location, cookie_header=None):
        self.send_response(303)
        self.send_header("Location", location)
        if cookie_header:
            self.send_header("Set-Cookie", cookie_header)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/static/"):
            status, content_type, data = static_file(path.replace("/static/", "", 1))
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/health":
            status, payload = health_payload()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return
        if path == "/login":
            self.send_html(login_page())
            return
        if path == "/logout":
            delete_session(self.session_token())
            self.redirect("/login", expired_cookie_header())
            return
        user = self.current_user()
        if not user:
            self.redirect("/login")
            return
        role = user["role"]
        if path == "/api/metrics":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(get_metrics(), indent=2).encode("utf-8"))
            return
        required_permissions = {
            "/tickets": "tickets",
            "/tickets/new": "tickets",
            "/workflows": "workflows",
            "/reports": "reports",
            "/monitoring": "monitoring",
            "/users": "users",
            "/executive": "executive",
        }
        required = required_permissions.get(path)
        if required and required not in ROLE_PERMISSIONS.get(role, set()):
            self.send_html(denied(role, user), 403)
            return
        routes = {
            "/": lambda: dashboard(role, user),
            "/tickets": lambda: tickets_page(role, user),
            "/tickets/new": lambda: new_ticket_page(role, user),
            "/workflows": lambda: workflows(role, user),
            "/reports": lambda: reports(role, user),
            "/monitoring": lambda: monitoring(role, user),
            "/users": lambda: users(role, user),
            "/executive": lambda: executive(role, user),
        }
        if path in routes:
            self.send_html(routes[path]())
            return
        self.send_html(layout("Not Found", role, "dashboard", '<section class="panel"><h2>Page not found</h2></section>', user), 404)

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            status, _ = health_payload()
            self.send_head_response(status, "application/json")
            return
        if parsed.path == "/login":
            self.send_head_response(200)
            return
        if parsed.path in {"/", "/api/metrics"}:
            if not self.current_user():
                self.send_head_response(401, "text/plain")
                return
            content_type = "application/json" if parsed.path in {"/health", "/api/metrics"} else "text/html; charset=utf-8"
            self.send_head_response(200, content_type)
            return
        self.send_head_response(404, "text/plain")

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        data = self.rfile.read(length).decode("utf-8")
        form = parse_qs(data)
        if parsed.path == "/login":
            user = authenticate(form.get("email", [""])[0], form.get("password", [""])[0])
            if not user:
                self.send_html(login_page("Invalid email or password"), 401)
                return
            token = create_session(user["id"])
            self.redirect("/", session_cookie_header(token))
            return
        user = self.current_user()
        if not user:
            self.redirect("/login")
            return
        role = user["role"]
        if parsed.path == "/tickets/create":
            if "tickets" not in ROLE_PERMISSIONS.get(role, set()):
                self.send_html(denied(role, user), 403)
                return
            try:
                create_ticket(form, role)
            except ValueError as exc:
                self.send_html(layout("Invalid Ticket", role, "tickets", f'<section class="panel"><h2>Invalid ticket</h2><p>{esc(exc)}</p><a class="button" href="/tickets/new">Back</a></section>', user), 400)
                return
            self.redirect("/tickets")
            return
        if parsed.path == "/workflows/update":
            if role not in {"ADMIN", "MANAGER"}:
                self.send_html(denied(role, user), 403)
                return
            try:
                update_workflow(form, user)
            except ValueError as exc:
                self.send_html(layout("Invalid Workflow", role, "workflows", f'<section class="panel"><h2>Invalid workflow action</h2><p>{esc(exc)}</p><a class="button" href="/workflows">Back</a></section>', user), 400)
                return
            self.redirect("/workflows")
            return
        self.send_html("Unsupported operation", 404)


def refresh_demo_metrics():
    now = datetime.now(UTC)
    with db_connect() as conn:
        count = conn.execute("SELECT COUNT(*) AS total FROM infrastructure_metrics").fetchone()["total"]
        if count >= 8:
            return
        for i in range(8):
            captured = (now - timedelta(minutes=15 * i)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO infrastructure_metrics
                (captured_at, cpu_percent, memory_percent, storage_percent, availability_percent)
                VALUES (?, ?, ?, ?, ?)
                """,
                (captured, 34 + i * 3, 58 + i * 2, 42 + i, 99.4 - (i * 0.03)),
            )
        conn.commit()


def main():
    init_db()
    refresh_demo_metrics()
    server = ThreadingHTTPServer((HOST, PORT), CloudDeskHandler)
    print(f"CloudDesk ITSM Cloud running at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
