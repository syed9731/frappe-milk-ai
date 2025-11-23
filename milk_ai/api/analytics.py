import frappe
from frappe import _
from frappe.utils import today, now_datetime, get_datetime

BUCKET_MINUTES = 15  # rollup interval (same as your summary scheduler)

# ============================================================
# Utility Helpers
# ============================================================

def _sanitize_dt(s: str) -> str:
    """Trim whitespace and smart quotes from date string."""
    return (s or "").strip().strip(" '\"“”‘’")

def _floor_to_bucket(dt, minutes=BUCKET_MINUTES):
    """Return the last completed rollup boundary for a given datetime."""
    floored_min = (dt.minute // minutes) * minutes
    return dt.replace(minute=floored_min, second=0, microsecond=0)

def _cast_daily_rows(rows):
    """Normalize daily result types."""
    out = []
    for r in rows:
        out.append({
            "d": str(r["d"]),
            "litres_sum": float(r.get("litres_sum") or 0),
            "packets_sum": float(r.get("packets_sum") or 0),
            "dow": int(r.get("dow") or 0),
        })
    return out

def _cast_avg_rows(rows):
    """Map weekday averages (dow → avg dict)."""
    m = {}
    for r in rows:
        dow = int(r.get("dow") or 0)
        m[dow] = {
            "weekday_avg_litres": float(r.get("weekday_avg_litres") or 0),
            "weekday_avg_packets": float(r.get("weekday_avg_packets") or 0),
        }
    return m


# ============================================================
# Query Functions
# ============================================================

def _query_daily(packet_type, from_dt, to_dt):
    """
    Fetch per-day totals for [from_dt, to_dt)
    using tabTraysSummary + tabTrays for tail if needed.
    """
    boundary = _floor_to_bucket(to_dt, BUCKET_MINUTES)
    use_tail = to_dt > boundary

    parts = []
    params = {
        "packet_type": packet_type,
        "from_date": from_dt,
        "to_date": to_dt,
    }

    # 1️⃣ Summary part — covers [from_dt, min(boundary, to_dt))
    daily_summary_end = min(boundary, to_dt)
    if daily_summary_end > from_dt:
        params["daily_summary_end"] = daily_summary_end
        parts.append("""
            SELECT
              DATE(s.run_start_time)      AS d,
              DAYOFWEEK(s.run_start_time) AS dow,
              SUM(s.total_litre_count)    AS litres_sum,
              SUM(s.total_packet_count)   AS packets_sum
            FROM `tabTraysSummary` s
            WHERE s.docstatus < 2
              AND s.packet_type = %(packet_type)s
              AND s.run_start_time >= %(from_date)s
              AND s.run_start_time  < %(daily_summary_end)s
            GROUP BY d, dow
        """)

    # 2️⃣ Tail part — covers [boundary, to_dt) if still in current bucket
    if use_tail:
        params["daily_tail_start"] = max(boundary, from_dt)
        parts.append("""
            SELECT
              DATE(t.creation)                AS d,
              DAYOFWEEK(t.creation)           AS dow,
              SUM(t.litres_calculated)        AS litres_sum,
              SUM(t.identified_packet_count)  AS packets_sum
            FROM `tabTrays` t
            WHERE t.docstatus < 2
              AND t.packet_type = %(packet_type)s
              AND t.creation >= %(daily_tail_start)s
              AND t.creation  < %(to_date)s
            GROUP BY d, dow
        """)

    # 3️⃣ No valid range (empty set)
    if not parts:
        return [], boundary, use_tail

    # 4️⃣ Combine and aggregate per day
    sql = f"""
        SELECT
          d,
          dow,
          SUM(litres_sum)  AS litres_sum,
          SUM(packets_sum) AS packets_sum
        FROM (
          {"\nUNION ALL\n".join(parts)}
        ) x
        GROUP BY d, dow
        ORDER BY d
    """
    rows = frappe.db.sql(sql, params, as_dict=True)
    return _cast_daily_rows(rows), boundary, use_tail


def _query_historical_averages(packet_type, from_dt, weeks=7):
    """
    Fetch weekday averages for the N-week window before from_dt,
    using only tabTraysSummary.
    """
    params = {
        "packet_type": packet_type,
        "from_date": from_dt,
        "weeks": weeks,
    }

    sql = """
        SELECT
          dow,
          AVG(litres_sum)  AS weekday_avg_litres,
          AVG(packets_sum) AS weekday_avg_packets
        FROM (
          SELECT
            DAYOFWEEK(s.run_start_time) AS dow,
            SUM(s.total_litre_count)    AS litres_sum,
            SUM(s.total_packet_count)   AS packets_sum
          FROM `tabTraysSummary` s
          WHERE s.docstatus < 2
            AND s.packet_type = %(packet_type)s
            AND s.run_start_time >= DATE_SUB(%(from_date)s, INTERVAL %(weeks)s WEEK)
            AND s.run_start_time  < %(from_date)s
          GROUP BY DATE(s.run_start_time), DAYOFWEEK(s.run_start_time)
        ) d
        GROUP BY dow
    """
    rows = frappe.db.sql(sql, params, as_dict=True)
    return _cast_avg_rows(rows)


def _merge_daily_with_averages(daily_rows, avg_map):
    """Attach weekday averages to daily rows by DOW."""
    out = []
    for r in daily_rows:
        a = avg_map.get(r["dow"], {"weekday_avg_litres": 0.0, "weekday_avg_packets": 0.0})
        out.append({
            "d": r["d"],
            "litres_sum": r["litres_sum"],
            "packets_sum": r["packets_sum"],
            "weekday_avg_litres": a["weekday_avg_litres"],
            "weekday_avg_packets": a["weekday_avg_packets"],
        })
    return out


# ============================================================
# Main API
# ============================================================

@frappe.whitelist(allow_guest=True)
def daily_with_weekday_avg(packet_type: str,
                           from_date: str = None,
                           to_date: str = None,
                           weeks: int = 7):
    """
    Returns daily totals for the given date range, and
    weekday averages over the prior N weeks.

    Uses tabTraysSummary for completed intervals and tabTrays
    only for the unfinished part of the current day.
    """
    # ---- Validate and defaults ----
    if not packet_type:
        frappe.throw("packet_type is required")

    if not from_date:
        from_date = f"{today()} 00:00:00"
    if not to_date:
        to_date = now_datetime()

    try:
        from_dt = get_datetime(_sanitize_dt(from_date))
        to_dt   = get_datetime(_sanitize_dt(to_date))
    except Exception:
        frappe.throw("Invalid from_date/to_date")

    if to_dt <= from_dt:
        frappe.throw("`to_date` must be greater than `from_date`.")

    try:
        weeks = max(1, int(weeks or 7))
    except Exception:
        weeks = 7

    # ---- Run queries ----
    daily_rows, boundary, used_tail = _query_daily(packet_type, from_dt, to_dt)
    avg_map = _query_historical_averages(packet_type, from_dt, weeks)
    combined = _merge_daily_with_averages(daily_rows, avg_map)

    # ---- Final response ----
    return {
        "data": combined,
        "meta": {
            "packet_type": packet_type,
            "from_date": str(from_dt),
            "to_date": str(to_dt),
            "weeks": weeks,
            "split": {
                "boundary": str(boundary),
                "used_tail": bool(used_tail),
            },
        },
    }
