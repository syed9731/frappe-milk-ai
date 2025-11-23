import frappe
from frappe import _
from frappe.utils import today, now_datetime, get_datetime





@frappe.whitelist(allow_guest=True)
def daily_with_weekday_avg(packet_type: str,
                           from_date: str=None,
                           to_date: str=None,
                           weeks: int=7):
    """
    Returns daily sums for [from_date, to_date) + weekday averages from the prior N weeks.

    Params:
      packet_type (str)  : required
      from_date (str)    : optional; default = start of today
      to_date (str)      : optional; default = now
      weeks (int)        : optional; default = 7 (history window length)
    """
    if not packet_type:
        frappe.throw("packet_type is required")

    # Defaults: start of today -> now
    if not from_date:
        from_date = f"{today()} 00:00:00"
    if not to_date:
        to_date = now_datetime()

    try:
        from_dt = get_datetime(from_date)
        to_dt   = get_datetime(to_date)
    except Exception:
        frappe.throw("Invalid from_date/to_date")

    if weeks is None:
        weeks = 7
    try:
        weeks = max(1, int(weeks))
    except Exception:
        weeks = 7

    sql = """
    WITH
    daily AS (
      SELECT
        DATE(t.creation)           AS d,
        DAYOFWEEK(t.creation)      AS dow,
        SUM(t.litres_calculated)   AS litres_sum,
        SUM(t.identified_packet_count) AS packets_sum
      FROM `tabTrays` t
      WHERE t.packet_type = %(packet_type)s
        AND t.creation >= %(from_date)s
        AND t.creation <  %(to_date)s
      GROUP BY d, dow
    ),
    hist_daily AS (
      SELECT
        DATE(t.creation)           AS d,
        DAYOFWEEK(t.creation)      AS dow,
        SUM(t.litres_calculated)   AS litres_sum,
        SUM(t.identified_packet_count) AS packets_sum
      FROM `tabTrays` t
      WHERE t.packet_type = %(packet_type)s
        AND t.creation >= DATE_SUB(%(from_date)s, INTERVAL %(weeks)s Week)
        AND t.creation <  %(from_date)s
      GROUP BY d, dow
    ),
    avg_by_dow AS (
      SELECT
        dow,
        AVG(litres_sum)  AS weekday_avg_litres,
        AVG(packets_sum) AS weekday_avg_packets
      FROM hist_daily
      GROUP BY dow
    )
    SELECT
      d,
      litres_sum,
      packets_sum,
      COALESCE(a.weekday_avg_litres, 0)  AS weekday_avg_litres,
      COALESCE(a.weekday_avg_packets, 0) AS weekday_avg_packets
    FROM daily x
    LEFT JOIN avg_by_dow a
      ON a.dow = x.dow
    ORDER BY d
    """
    params = {
        "packet_type": packet_type,
        "from_date": from_dt,
        "to_date": to_dt,
        "weeks": weeks
    }
    rows = frappe.db.sql(sql, params, as_dict=True)
    return {
        "data": rows,
        "meta": {
            "packet_type": packet_type,
            "from_date": str(from_dt),
            "to_date": str(to_dt),
            "weeks": weeks
        }
    }
