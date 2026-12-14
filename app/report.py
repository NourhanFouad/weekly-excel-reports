"""Building one week's numbers and rendering them as a report."""


def _summary(rows):
    revenue = sum(row["quantity"] * row["unit_price_cents"] for row in rows)
    orders = len(rows)
    units = sum(row["quantity"] for row in rows)
    return {
        "revenue_cents": revenue,
        "orders": orders,
        "units": units,
        "average_cents": int(round(revenue / orders)) if orders else 0,
    }


def _top_products(rows, limit=5):
    totals = {}
    for row in rows:
        entry = totals.setdefault(row["product"], {"product": row["product"], "units": 0, "revenue": 0})
        entry["units"] += row["quantity"]
        entry["revenue"] += row["quantity"] * row["unit_price_cents"]
    return sorted(totals.values(), key=lambda item: -item["revenue"])[:limit]


def _by_day(rows, start, end):
    from datetime import date, timedelta

    days = {}
    day = date.fromisoformat(start)
    while day <= date.fromisoformat(end):
        days[day.isoformat()] = 0
        day += timedelta(days=1)
    for row in rows:
        if row["sold_on"] in days:
            days[row["sold_on"]] += row["quantity"] * row["unit_price_cents"]
    return list(days.items())


def build_report(db, start, end):
    """Return the week's report, or None when the week has no sales."""
    rows = db.execute(
        "SELECT * FROM sales WHERE sold_on BETWEEN ? AND ?", (start, end)
    ).fetchall()
    if not rows:
        return None

    summary = _summary(rows)
    previous = db.execute(
        "SELECT * FROM sales WHERE sold_on BETWEEN date(?, '-7 days') AND date(?, '-7 days')",
        (start, end),
    ).fetchall()
    previous_summary = _summary(previous)
    if previous_summary["revenue_cents"]:
        change_bp = int(round(
            (summary["revenue_cents"] - previous_summary["revenue_cents"])
            / previous_summary["revenue_cents"] * 10000
        ))
    else:
        change_bp = 0

    summary["change_bp"] = change_bp
    return {
        "start": start,
        "end": end,
        "summary": summary,
        "previous": previous_summary,
        "change_bp": change_bp,
        "top": _top_products(rows),
        "days": _by_day(rows, start, end),
        "rows": len(rows),
    }


def _money(cents):
    return f"EGP {cents / 100:,.2f}"


def render_html(report, to_email=""):
    summary = report["summary"]
    change = report["change_bp"] / 100
    direction = "up" if change > 0 else ("down" if change < 0 else "flat")
    rows = "".join(
        f"<tr><td>{day}</td><td>{_money(value)}</td></tr>" for day, value in report["days"]
    )
    top = "".join(
        f"<tr><td>{item['product']}</td><td>{item['units']}</td><td>{_money(item['revenue'])}</td></tr>"
        for item in report["top"]
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Weekly report {report['start']} to {report['end']}</title>
<style>
 body {{ font-family: system-ui, sans-serif; color:#16202a; max-width:720px; margin:0 auto; padding:24px; }}
 h1 {{ font-size:22px; }} table {{ width:100%; border-collapse:collapse; margin:12px 0 22px; font-size:14px; }}
 th,td {{ text-align:left; padding:7px 6px; border-bottom:1px solid #e6ebf0; }}
 .kpi {{ display:flex; gap:24px; flex-wrap:wrap; margin:16px 0; }}
 .kpi div {{ background:#f5f8fa; border-radius:8px; padding:12px 16px; }}
 .kpi span {{ display:block; color:#5b6b7c; font-size:12px; text-transform:uppercase; letter-spacing:.05em; }}
 .kpi strong {{ font-size:20px; }}
 .{direction} {{ color:{'#1b6b3a' if direction == 'up' else ('#a12a1f' if direction == 'down' else '#5b6b7c')}; }}
</style></head><body>
<h1>Weekly report</h1>
<p>{report['start']} to {report['end']}{f' &middot; for {to_email}' if to_email else ''}</p>
<div class="kpi">
  <div><span>Revenue</span><strong>{_money(summary['revenue_cents'])}</strong></div>
  <div><span>Sales</span><strong>{summary['orders']}</strong></div>
  <div><span>Units</span><strong>{summary['units']}</strong></div>
  <div><span>Average</span><strong>{_money(summary['average_cents'])}</strong></div>
  <div><span>vs last week</span><strong class="{direction}">{change:+.2f}%</strong></div>
</div>
<h2>By day</h2>
<table><thead><tr><th>Day</th><th>Revenue</th></tr></thead><tbody>{rows}</tbody></table>
<h2>Best sellers</h2>
<table><thead><tr><th>Product</th><th>Units</th><th>Revenue</th></tr></thead><tbody>{top}</tbody></table>
<p style="color:#5b6b7c;font-size:13px">Generated from {report['rows']} rows. Sample data.</p>
</body></html>"""
