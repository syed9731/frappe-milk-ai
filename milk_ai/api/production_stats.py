import frappe
from frappe import _
from frappe.utils import get_datetime

@frappe.whitelist(allow_guest=True)
def get_production_stats(from_datetime=None, to_datetime=None):
    """
    Return production stats from tabTrays within a datetime range on the `creation` column.

    Args:
        from_datetime (str): inclusive lower bound for creation
        to_datetime   (str): exclusive upper bound for creation

    Raises:
        frappe.ValidationError: if parameters are missing or invalid
    """

    # Require both params
    if not from_datetime or not to_datetime:
        frappe.throw(_("Both 'from_datetime' and 'to_datetime' parameters are required."))

    # Validate and normalize
    try:
        from_dt = get_datetime(from_datetime)
        to_dt = get_datetime(to_datetime)
    except Exception:
        frappe.throw(_("Invalid datetime format. Use 'YYYY-MM-DD HH:MM:SS'."))

    if to_dt <= from_dt:
        frappe.throw(_("`to_datetime` must be greater than `from_datetime`."))

    # Half-open interval for robustness and index-friendliness
    sql = """
        SELECT
            COALESCE(SUM(litres_calculated), 0)       AS total_milk_litres,
            COALESCE(SUM(identified_packet_count), 0) AS total_packets,
            COALESCE(COUNT(DISTINCT tray_id), 0)      AS total_trays
        FROM `tabTrays`
        WHERE docstatus < 2
          AND creation >= %s
          AND creation < %s
    """

    row = frappe.db.sql(sql, (from_dt, to_dt), as_dict=True)[0]

    return {
        "message": {
            "total_milk_litres": float(row.get("total_milk_litres") or 0),
            "total_trays": int(row.get("total_trays") or 0),
            "total_packets": int(row.get("total_packets") or 0),
        }
    }
