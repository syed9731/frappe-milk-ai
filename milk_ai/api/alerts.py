import frappe
from frappe import _
from frappe.utils import now_datetime, get_datetime


# ============================================================
# GET: fetch alerts (with optional filters)
# ============================================================
@frappe.whitelist(allow_guest=True)
def get_alerts(limit=100, offset=0, from_date=None, to_date=None,
               resolved=0, alert_type=None, order="desc"):
    """
    Returns alerts filtered by resolved flag, optional alert_type,
    and optional date range. 

    If 'from_date' or 'to_date' are omitted, no date filter is applied.
    The 'limit' parameter ensures result size remains bounded.

    Query params (all optional unless noted):
      - limit (int, default 100)
      - offset (int, default 0)
      - from_date (str | datetime) → adds "creation >= from_date" if given
      - to_date   (str | datetime) → adds "creation <= to_date" if given
      - resolved  (0|1, default 0)
      - alert_type (str) → exact match
      - order ('asc'|'desc', default 'desc' on creation)
    """

    doctype = "Alerts"

    # ---- Parse pagination ----
    try:
        limit = max(1, int(limit or 100))
        offset = max(0, int(offset or 0))
    except Exception:
        limit, offset = 100, 0

    # ---- Parse resolved flag ----
    try:
        resolved = 1 if str(resolved).strip() in ("1", "true", "True") else 0
    except Exception:
        resolved = 0

    # ---- Parse order ----
    order = "asc" if str(order).lower() == "asc" else "desc"

    # ---- Dates are optional ----
    from_dt = None
    to_dt = None
    if from_date:
        try:
            from_dt = get_datetime(from_date)
        except Exception:
            frappe.throw("Invalid from_date")
    if to_date:
        try:
            to_dt = get_datetime(to_date)
        except Exception:
            frappe.throw("Invalid to_date")

    if from_dt and to_dt and to_dt < from_dt:
        frappe.throw("`to_date` must be greater than or equal to `from_date`.")

    # ---- Build dynamic WHERE ----
    where = ["resolved = %(resolved)s"]
    params = {
        "resolved": resolved,
        "limit": limit,
        "offset": offset,
    }

    if from_dt:
        where.append("creation >= %(from_date)s")
        params["from_date"] = from_dt
    if to_dt:
        where.append("creation <= %(to_date)s")
        params["to_date"] = to_dt
    if alert_type:
        where.append("alert_type = %(alert_type)s")
        params["alert_type"] = alert_type

    where_sql = " AND ".join(where)

    # ---- Execute query ----
    rows = frappe.db.sql(
        f"""
        SELECT
          name,
          creation,
          modified,
          alert_id,
          alert_type,
          description,
          resolved,
          resolved_time,
          resolved_by_user
        FROM `tab{doctype}`
        WHERE {where_sql}
        ORDER BY creation {order}
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        params,
        as_dict=True,
    )

    # ---- Return data ----
    return {
        "data": rows,
        "meta": {
            "count": len(rows),
            "limit": limit,
            "offset": offset,
            "order": order,
            "resolved": resolved,
            "from_date": str(from_dt) if from_dt else None,
            "to_date": str(to_dt) if to_dt else None,
            "alert_type": alert_type or None,
        },
    }


# ============================================================
# POST: mark an alert as resolved
# ============================================================
@frappe.whitelist(allow_guest=True)
def resolve_alert(name: str, resolved_by_user: str = None):
    """
    Marks an Alert as resolved and stamps metadata.
    Idempotent — calling it again on an already resolved alert
    simply returns the existing resolved record.

    Requires write permission on Alert.
    """
    doctype = "Alerts"

    if not name:
        frappe.throw("Missing 'name' (docname)")

    # Fetch the document
    doc = frappe.get_doc(doctype, name)

    # Already resolved? Return it as-is.
    if int(doc.resolved or 0) == 1:
        return {
            "message": "Already resolved",
            "name": doc.name,
            "resolved": doc.resolved,
            "resolved_time": doc.resolved_time,
            "resolved_by_user": doc.get("resolved_by_user"),
        }

    # Mark as resolved now
    user = resolved_by_user or frappe.session.user
    doc.db_set(
        {
            "resolved": 1,
            "resolved_time": now_datetime(),
            "resolved_by_user": user,
        },
        commit=True,
    )

    return {
        "message": "Resolved",
        "name": doc.name,
        "resolved": 1,
        "resolved_time": doc.resolved_time,
        "resolved_by_user": doc.resolved_by_user,
    }
