import io

import pytest
from openpyxl import Workbook

from app import create_app, get_db, week_bounds
from app.commands import run_weekly_report
from app.report import build_report

SHEET = (
    "date,product,quantity,unit price,customer\n"
    "2026-03-02,Bread,2,35.00,Sara\n"
    "2026-03-02,Coffee,1,45.00,Omar\n"
    "2026-03-04,Bread,3,35.00,Sara\n"
    "2026-02-24,Bread,1,35.00,Old week\n"
)


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "r.sqlite"),
                       "REPORT_DIR": str(tmp_path / "reports"), "SECRET_KEY": "t",
                       "REPORT_EMAIL": "owner@example.test"})


@pytest.fixture
def client(app):
    return app.test_client()


def load(client, payload=SHEET):
    return client.post("/upload", data={"file": (io.BytesIO(payload.encode()), "sales.csv")},
                       content_type="multipart/form-data", follow_redirects=True)


def test_week_bounds_start_on_monday():
    assert week_bounds("2026-03-04") == ("2026-03-02", "2026-03-08")
    assert week_bounds("2026-03-02") == ("2026-03-02", "2026-03-08")


def test_upload_then_report(client, app):
    load(client)
    response = client.post("/reports", data={"week": "2026-03-04"}, follow_redirects=True)
    assert b"2026-03-02" in response.data
    assert b"Emails recorded" in response.data
    with app.app_context():
        report = get_db().execute("SELECT * FROM reports").fetchone()
    assert report["revenue_cents"] == 2 * 3500 + 4500 + 3 * 3500
    assert report["orders"] == 3


def test_report_file_is_written(client, app, tmp_path):
    load(client)
    client.post("/reports", data={"week": "2026-03-04"})
    path = tmp_path / "reports" / "weekly-2026-03-02.html"
    assert path.exists()
    assert "Weekly report" in path.read_text()


def test_change_against_the_previous_week(client, app):
    load(client)
    client.post("/reports", data={"week": "2026-03-04"})
    with app.app_context():
        report = get_db().execute("SELECT * FROM reports").fetchone()
    # previous week had one loaf at 35.00 = 3500; this week 20000
    assert report["change_bp"] > 40000


def test_cli_builds_last_week(app, client):
    load(client)
    result = run_weekly_report(app, week="2026-03-04", to_email="owner@example.test")
    assert result["start"] == "2026-03-02"
    with app.app_context():
        outbox = get_db().execute("SELECT * FROM outbox").fetchall()
    assert outbox and "Weekly report" in outbox[0]["subject"]
    assert outbox[0]["to_email"] == "owner@example.test"


def test_a_week_with_no_sales_reports_nothing(app, client):
    load(client)
    assert run_weekly_report(app, week="2026-05-05") is None


def test_rerunning_a_week_updates_the_same_report(client, app):
    load(client)
    client.post("/reports", data={"week": "2026-03-04"})
    client.post("/reports", data={"week": "2026-03-04"})
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) AS n FROM reports").fetchone()["n"] == 1


def test_xlsx_is_accepted(client, app):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["date", "product", "quantity", "unit price"])
    sheet.append(["2026-03-05", "Cake", 1, 120])
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = client.post("/upload", data={"file": (io.BytesIO(buffer.getvalue()), "s.xlsx")},
                           content_type="multipart/form-data", follow_redirects=True)
    assert b"Loaded 1 rows" in response.data


def test_missing_column_is_refused(client):
    response = load(client, "date,product\n2026-03-02,Bread\n")
    assert b"Missing column" in response.data


def test_report_shows_the_week(client):
    load(client)
    client.post("/reports", data={"week": "2026-03-04"})
    page = client.get("/reports/1").data
    assert b"2026-03-02" in page
    assert b"owner@example.test" in page
