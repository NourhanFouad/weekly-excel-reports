# Weekly reports from a spreadsheet

Load a sales sheet once, then let a scheduled command build the week's report:
revenue, sales, units, average, the change against the previous week, a
day-by-day table and the best sellers — saved as an HTML file and recorded as
the email that would go out.

## What it does

- **Load a sheet**: CSV or Excel with date, product, quantity and price (plus an
  optional customer column), headers in English or Arabic. Unreadable rows are
  skipped and counted; a missing column is refused with its name.
- **Build a week**: pick any date, and the app works out that Monday-to-Sunday
  week, computes the numbers, and compares them with the week before.
- **Saved report**: an HTML file at `instance/reports/weekly-YYYY-MM-DD.html`
  plus a row in the reports list, so you can open any past week.
- **The email**: each report records the message it would send — recipient,
  subject with the revenue, and the HTML body — in an outbox table.
- **On a schedule**: `flask --app app weekly-report` builds last week's report,
  which is one cron line:

  ```
  0 8 * * 1  cd /path/to/app && FLASK_APP=app flask weekly-report
  ```

## What it does not do

- **It does not send email.** The outbox is a table; a real sender means calling
  your SMTP or API provider where the outbox row is written. That is the one
  line between this demo and a working weekly email.
- No logins: it is a single-user tool. Keep it on your machine or behind your
  host's basic auth.
- The week is Monday to Sunday and the time zone is the server's; there is no
  per-business calendar.
- No costs, so no profit; no charts beyond the day-by-day table.
- The sample sheet in `data/` is generated, not a real business's sales.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export REPORT_EMAIL=owner@example.test
python app.py                       # http://127.0.0.1:5012
flask --app app weekly-report       # last week, on demand or from cron
```

Upload `data/sample_sales.csv` to see a month of sample sales.

## Tests

```bash
PYTHONPATH=. pytest -q
```

10 tests: week bounds start on Monday, upload then report, the report file is
written, the change against the previous week, the CLI builds last week and
records the email, a week with no sales reports nothing, re-running a week
updates the same report, an Excel file is accepted, a missing column is refused,
and the report page shows the week.

## Layout

```
app/__init__.py     app factory, upload, report routes, storage
app/report.py       the week's numbers and the HTML report
app/sheet.py        CSV/Excel parsing
app/commands.py     flask weekly-report
app/templates/      index and report pages
data/sample_sales.csv
tests/test_reports.py
```
