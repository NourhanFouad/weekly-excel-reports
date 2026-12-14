"""`flask weekly-report`: build last week's report and queue the email."""

from datetime import date, timedelta

import click
from flask import current_app

from . import get_db, save_report, week_bounds
from .report import build_report, render_html


def run_weekly_report(app, week=None, to_email=None):
    """Build the report for a week. `week` is any date inside it."""
    with app.app_context():
        db = get_db()
        week = week or (date.today() - timedelta(days=7)).isoformat()
        start, end = week_bounds(week)
        report = build_report(db, start, end)
        if report is None:
            return None
        html = render_html(report, to_email if to_email is not None else app.config["REPORT_EMAIL"])
        report_id = save_report(db, start, end, report["summary"], html,
                                to_email if to_email is not None else app.config["REPORT_EMAIL"])
        from pathlib import Path

        path = Path(app.config["REPORT_DIR"]) / f"weekly-{start}.html"
        path.write_text(html, encoding="utf-8")
        return {"report_id": report_id, "start": start, "end": end, "path": str(path),
                "revenue_cents": report["summary"]["revenue_cents"]}


def register_cli(app):
    @app.cli.command("weekly-report")
    @click.option("--week", default=None, help="Any date inside the week, YYYY-MM-DD.")
    @click.option("--email", default=None, help="Override the report email address.")
    def weekly_report(week, email):
        """Build the weekly report and record the email that would be sent."""
        result = run_weekly_report(app, week=week, to_email=email)
        if result is None:
            click.echo("no sales in that week")
            return
        click.echo(f"report for {result['start']}..{result['end']} saved to {result['path']}")
