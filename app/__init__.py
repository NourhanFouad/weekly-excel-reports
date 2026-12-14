"""Weekly reports from a spreadsheet.

Upload a sales sheet once, then run `flask weekly-report` from cron: it builds
the week's summary, saves an HTML report, records the email it would send, and
keeps a list of past reports. Nothing is emailed from here; the outbox is where
a real sender plugs in.
"""

import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from flask import Flask, current_app, flash, g, redirect, render_template, request, url_for

from .report import build_report, render_html
from .sheet import parse_sheet

SCHEMA = """
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sold_on TEXT NOT NULL,
    product TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL,
    customer TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_start TEXT NOT NULL UNIQUE,
    week_end TEXT NOT NULL,
    revenue_cents INTEGER NOT NULL,
    orders INTEGER NOT NULL,
    units INTEGER NOT NULL,
    change_bp INTEGER NOT NULL DEFAULT 0,
    html TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER REFERENCES reports(id) ON DELETE CASCADE,
    to_email TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def week_bounds(any_day, week_start_weekday=0):
    """Monday..Sunday for the week containing `any_day` (an ISO date string)."""
    day = date.fromisoformat(any_day)
    start = day - timedelta(days=(day.weekday() - week_start_weekday) % 7)
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def sales_between(db, start, end):
    return db.execute(
        "SELECT * FROM sales WHERE sold_on BETWEEN ? AND ? ORDER BY sold_on",
        (start, end),
    ).fetchall()


def save_report(db, start, end, summary, html, to_email=""):
    """Store the report (one per week) and the email that would be sent."""
    existing = db.execute("SELECT * FROM reports WHERE week_start = ?", (start,)).fetchone()
    if existing is not None:
        db.execute(
            "UPDATE reports SET week_end = ?, revenue_cents = ?, orders = ?, units = ?, "
            "change_bp = ?, html = ? WHERE id = ?",
            (end, summary["revenue_cents"], summary["orders"], summary["units"],
             summary["change_bp"], html, existing["id"]),
        )
        report_id = existing["id"]
    else:
        cur = db.execute(
            "INSERT INTO reports (week_start, week_end, revenue_cents, orders, units, change_bp, html) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (start, end, summary["revenue_cents"], summary["orders"], summary["units"],
             summary["change_bp"], html),
        )
        report_id = cur.lastrowid
    subject = f"Weekly report {start} to {end}: EGP {summary['revenue_cents'] / 100:,.2f}"
    db.execute(
        "INSERT INTO outbox (report_id, to_email, subject, body) VALUES (?, ?, ?, ?)",
        (report_id, to_email, subject, html),
    )
    db.commit()
    return report_id


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "demo-key-not-for-production"),
        DATABASE=os.environ.get("DATABASE", str(Path(app.instance_path) / "reports.sqlite")),
        REPORT_DIR=os.environ.get("REPORT_DIR", str(Path(app.instance_path) / "reports")),
        REPORT_EMAIL=os.environ.get("REPORT_EMAIL", ""),
    )
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["REPORT_DIR"], exist_ok=True)
    with app.app_context():
        get_db().executescript(SCHEMA)
        get_db().commit()

    @app.get("/")
    def index():
        db = get_db()
        rows = db.execute("SELECT * FROM reports ORDER BY week_start DESC LIMIT 30").fetchall()
        count = db.execute("SELECT COUNT(*) AS n FROM sales").fetchone()["n"]
        first = db.execute("SELECT MIN(sold_on) AS d FROM sales").fetchone()["d"]
        last = db.execute("SELECT MAX(sold_on) AS d FROM sales").fetchone()["d"]
        return render_template("index.html", reports=rows, rows=count, first=first, last=last,
                               email=app.config["REPORT_EMAIL"])

    @app.post("/upload")
    def upload():
        upload_file = request.files.get("file")
        if upload_file is None or not upload_file.filename:
            flash("Choose a CSV or Excel file first.", "error")
            return redirect(url_for("index"))
        try:
            rows, skipped = parse_sheet(upload_file.filename, upload_file.read())
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("index"))
        if not rows:
            flash("No usable rows in that file.", "error")
            return redirect(url_for("index"))
        db = get_db()
        db.execute("DELETE FROM sales")
        db.executemany(
            "INSERT INTO sales (sold_on, product, quantity, unit_price_cents, customer) "
            "VALUES (:sold_on, :product, :quantity, :unit_price_cents, :customer)",
            rows,
        )
        db.commit()
        flash(f"Loaded {len(rows)} rows, skipped {skipped}.", "success")
        return redirect(url_for("index"))

    @app.post("/reports")
    def make_report():
        week = request.form.get("week") or date.today().isoformat()
        db = get_db()
        start, end = week_bounds(week)
        report = build_report(db, start, end)
        if report is None:
            flash("No sales in that week.", "warning")
            return redirect(url_for("index"))
        html = render_html(report, app.config["REPORT_EMAIL"])
        report_id = save_report(db, start, end, report["summary"], html, app.config["REPORT_EMAIL"])
        path = Path(app.config["REPORT_DIR"]) / f"weekly-{start}.html"
        path.write_text(html, encoding="utf-8")
        flash(f"Report for {start} saved to {path.name}.", "success")
        return redirect(url_for("show_report", report_id=report_id))

    @app.get("/reports/<int:report_id>")
    def show_report(report_id):
        report = get_db().execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if report is None:
            return "Not found", 404
        outbox = get_db().execute(
            "SELECT * FROM outbox WHERE report_id = ? ORDER BY id DESC", (report_id,)
        ).fetchall()
        return render_template("report.html", report=report, outbox=outbox)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    from .commands import register_cli

    register_cli(app)
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5012)
