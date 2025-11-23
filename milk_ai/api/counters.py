import frappe
from frappe import _
from frappe.utils import get_datetime

def _csv_list(val):
    """Return None or a list of trimmed strings (supports single value or CSV)."""
    if val is None:
        return None
    parts = [p.strip() for p in str(val).split(",")]
    parts = [p for p in parts if p != ""]
    return parts if parts else None

@frappe.whitelist(allow_guest=True)
def getCurdCounts(from_datetime=None, to_datetime=None,
                      machine_id=None, packet_type=None, head=None):
    """
    Sum derived_count from tabModbusCounter grouped by (machine_id, packet_type, head).

    Required:
      - from_datetime (str|datetime)
      - to_datetime   (str|datetime)

    Optional (exact match; CSV supported for multi-select):
      - machine_id    (e.g. "81,82,83")
      - packet_type   (e.g. "1000ml,500ml")
      - head          (e.g. "A,B")

    Example:
        api/method/milk_ai.api.counters.getCurdCounts?from_datetime=2025-10-28%2000:00:00&to_datetime=2025-10-29%2000:00:00&machine_id=81,82&packet_type=1000ml,500ml&head=A,B 
   """

    # --- validate required dates ---
    if not from_datetime or not to_datetime:
        frappe.throw(_("Both 'from_datetime' and 'to_datetime' are required."))

    try:
        from_dt = get_datetime(from_datetime)
        to_dt   = get_datetime(to_datetime)
    except Exception:
        frappe.throw(_("Invalid datetime format. Use 'YYYY-MM-DD HH:MM:SS'."))

    if to_dt <= from_dt:
        frappe.throw(_("`to_datetime` must be greater than `from_datetime`."))

    # --- optional filters (CSV supported) ---
    machine_ids = _csv_list(machine_id)
    packet_types = _csv_list(packet_type)
    heads = _csv_list(head)

    # --- build WHERE ---
    where = [
        "tc.creation >= %s",
        "tc.creation  < %s",
    ]
    params = [from_dt, to_dt]

    if machine_ids:
        where.append(f"tc.machine_id IN ({', '.join(['%s'] * len(machine_ids))})")
        params.extend(machine_ids)

    if packet_types:
        where.append(f"tc.packet_type IN ({', '.join(['%s'] * len(packet_types))})")
        params.extend(packet_types)

    if heads:
        where.append(f"tc.head IN ({', '.join(['%s'] * len(heads))})")
        params.extend(heads)

    where_sql = " AND ".join(where)

    # --- query ---
    sql = f"""
        SELECT
            tc.machine_id,
            tc.packet_type,
            tc.head,
            COALESCE(SUM(tc.derived_count), 0) AS total_derived_count
        FROM `tabModbusCounter` tc
        WHERE {where_sql}
        GROUP BY tc.machine_id, tc.packet_type, tc.head
        ORDER BY tc.machine_id, tc.packet_type, tc.head
    """
    rows = frappe.db.sql(sql, params, as_dict=True)

    # --- cast and return ---
    for r in rows:
        # machine_id might come as Decimal/str depending on DB driver; keep as int if possible
        try:
            r["machine_id"] = int(r["machine_id"]) if r.get("machine_id") is not None else None
        except Exception:
            pass
        r["total_derived_count"] = float(r.get("total_derived_count") or 0)

    return {
        "message": rows,
        "meta": {
            "from_datetime": str(from_dt),
            "to_datetime": str(to_dt),
            "filters": {
                "machine_id": machine_ids,
                "packet_type": packet_types,
                "head": heads,
            },
            "group_by": ["machine_id", "packet_type", "head"],
            "metric": "sum(derived_count)"
        }
    }


@frappe.whitelist(allow_guest=True)
def getMilkCounts(from_datetime=None, to_datetime=None, machine_id=None):
    """
    Returns the sum of derived_count from tabOpticalCount grouped by machine_id.

    Required:
      - from_datetime (str|datetime)
      - to_datetime   (str|datetime)

    Optional:
      - machine_id (str|CSV, e.g. "16,17,63")

    Example:
      /api/method/milk_ai.api.counters.getMilkCounts
        ?from_datetime=2025-10-28%2000:00:00
        &to_datetime=2025-10-28%2018:30:00
        &machine_id=16,17,63
    """

    # --- validate required params ---
    if not from_datetime or not to_datetime:
        frappe.throw(_("Both 'from_datetime' and 'to_datetime' are required."))

    # --- parse datetimes ---
    try:
        from_dt = get_datetime(from_datetime)
        to_dt   = get_datetime(to_datetime)
    except Exception:
        frappe.throw(_("Invalid datetime format. Use 'YYYY-MM-DD HH:MM:SS'."))

    if to_dt <= from_dt:
        frappe.throw(_("`to_datetime` must be greater than `from_datetime`."))

    # --- optional filters ---
    machine_ids = _csv_list(machine_id)

    # --- build WHERE ---
    where = [
        "toc.creation >= %s",
        "toc.creation  < %s",
    ]
    params = [from_dt, to_dt]

    if machine_ids:
        where.append(f"toc.machine_id IN ({', '.join(['%s'] * len(machine_ids))})")
        params.extend(machine_ids)

    where_sql = " AND ".join(where)

    # --- query ---
    sql = f"""
        SELECT
            toc.machine_id,
            COALESCE(SUM(toc.derived_count), 0) AS total_derived_count
        FROM `tabOpticalCount` toc
        WHERE {where_sql}
        GROUP BY toc.machine_id
        ORDER BY toc.machine_id
    """

    rows = frappe.db.sql(sql, params, as_dict=True)

    # --- normalize types ---
    for r in rows:
        try:
            r["machine_id"] = int(r["machine_id"]) if r.get("machine_id") is not None else None
        except Exception:
            pass
        r["total_derived_count"] = float(r.get("total_derived_count") or 0)

    return {
        "message": rows,
        "meta": {
            "from_datetime": str(from_dt),
            "to_datetime": str(to_dt),
            "filters": {"machine_id": machine_ids},
            "group_by": ["machine_id"],
            "metric": "sum(derived_count)",
        },
    }