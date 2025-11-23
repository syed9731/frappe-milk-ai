import frappe
from frappe import _
from frappe.utils import get_datetime

def _sanitize_dt(s: str) -> str:
    """Clean smart quotes and extra whitespace from datetime strings."""
    return (s or "").strip().strip(" '\"“”‘’")

def _parse_csv_param(val: str, param_name: str):
    """
    Parse a comma-separated string like: "BLUE,Toned"
    Returns list[str] or None if not provided.
    If provided but empty/invalid -> throws.
    """
    if val is None:
        return None  # optional if omitted

    # normalize and split
    parts = [p.strip().strip(" '\"“”‘’") for p in str(val).split(",")]
    # remove empties
    parts = [p for p in parts if p]

    if not parts:
        frappe.throw(_(f"If provided, '{param_name}' must be a comma-separated list with at least one value."))

    # dedupe while preserving order
    seen, deduped = set(), []
    for p in parts:
        if p not in seen:
            seen.add(p)
            deduped.append(p)

    if len(deduped) > 200:
        frappe.throw(_(f"'{param_name}' has too many values (>200)."))

    return deduped

@frappe.whitelist(allow_guest=True)
def get_product_oldvolumes(from_datetime=None, to_datetime=None,
                        packet_type=None, quantity_type=None):
    """
    Returns grouped production stats (by packet_type & quantity_type)
    between [from_datetime, to_datetime) using `creation` column.

    Required:
      - from_datetime: "YYYY-MM-DD HH:MM:SS"
      - to_datetime:   "YYYY-MM-DD HH:MM:SS"

    Optional (comma-separated strings only):
      - packet_type:   e.g. "BLUE,Toned"
      - quantity_type: e.g. "one,half"
    """

    # Required date params
    if not from_datetime or not to_datetime:
        frappe.throw(_("Both 'from_datetime' and 'to_datetime' parameters are required."))

    from_datetime = _sanitize_dt(from_datetime)
    to_datetime   = _sanitize_dt(to_datetime)

    try:
        from_dt = get_datetime(from_datetime)
        to_dt   = get_datetime(to_datetime)
    except Exception: 
        frappe.throw(_("Invalid datetime format. Use 'YYYY-MM-DD HH:MM:SS'."))

    if to_dt <= from_dt:
        frappe.throw(_("`to_datetime` must be greater than `from_datetime`."))

    # Optional CSV filters
    packet_types   = _parse_csv_param(packet_type, "packet_type")
    quantity_types = _parse_csv_param(quantity_type, "quantity_type")

    # Build WHERE
    where = [
        "t.docstatus < 2",
        "t.creation >= %s",
        "t.creation  < %s",
    ]
    params = [from_dt, to_dt]

    if packet_types:
        where.append(f"t.packet_type IN ({', '.join(['%s'] * len(packet_types))})")
        params.extend(packet_types)

    if quantity_types:
        where.append(f"t.quantity_type IN ({', '.join(['%s'] * len(quantity_types))})")
        params.extend(quantity_types)

    where_sql = " AND ".join(where)

    sql = f"""
        SELECT
            t.packet_type,
            t.quantity_type,
            COALESCE(SUM(t.litres_calculated), 0)       AS total_milk_litres,
            COALESCE(COUNT(t.tray_id), 0)               AS total_trays,
            COALESCE(SUM(t.identified_packet_count), 0) AS total_packets
        FROM `tabTrays` t
        WHERE {where_sql}
        GROUP BY t.packet_type, t.quantity_type
        ORDER BY t.packet_type IS NULL, t.packet_type,
                 t.quantity_type IS NULL, t.quantity_type
    """

    print(sql)
    rows = frappe.db.sql(sql, params, as_dict=True)

    return {
        "message": [{
            "packet_type": r.get("packet_type"),
            "quantity_type": r.get("quantity_type"),
            "total_milk_litres": float(r.get("total_milk_litres") or 0),
            "total_trays": int(r.get("total_trays") or 0),
            "total_packets": int(r.get("total_packets") or 0),
        } for r in rows]
    }


