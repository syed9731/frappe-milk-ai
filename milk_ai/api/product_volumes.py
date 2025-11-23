import frappe
from frappe import _
from frappe.utils import get_datetime, getdate, now_datetime

BUCKET_MINUTES = 15  # rollup every 15 min

def _sanitize_dt(s: str) -> str:
    return (s or "").strip().strip(" '\"“”‘’")

def _parse_csv_param(val: str, param_name: str):
    if val is None:
        return None
    parts = [p.strip().strip(" '\"“”‘’") for p in str(val).split(",")]
    parts = [p for p in parts if p]
    if not parts:
        frappe.throw(_(f"If provided, '{param_name}' must be a comma-separated list with at least one value."))
    return parts

def _parse_optional_int(val, param_name: str):
    """Return int(val) or None. Reject non-integers."""
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(str(val).strip())
    except Exception:
        frappe.throw(_(f"'{param_name}' must be an integer."))

def _floor_to_bucket(dt, minutes=BUCKET_MINUTES):
    """Return last completed interval boundary for given datetime."""
    floored_min = (dt.minute // minutes) * minutes
    return dt.replace(minute=floored_min, second=0, microsecond=0)

@frappe.whitelist(allow_guest=True)
def get_product_volumes(from_datetime=None, to_datetime=None,
                        packet_type=None, quantity_type=None,
                        conveyor=None):
    """
    Smart product volume API.

    - Uses tabTraysSummary for past data and completed 15-min buckets of today.
    - Uses tabTrays only for the small delta window (after last rollup interval).
    - Optional filters:
        * packet_type: CSV list
        * quantity_type: CSV list
        * conveyor: integer -> filters s/t.conveyor_belt_number
    """

    # --- validate & parse ---
    if not from_datetime or not to_datetime:
        frappe.throw(_("Both 'from_datetime' and 'to_datetime' are required."))

    from_dt = get_datetime(_sanitize_dt(from_datetime))
    to_dt   = get_datetime(_sanitize_dt(to_datetime))
    if to_dt <= from_dt:
        frappe.throw(_("`to_datetime` must be greater than `from_datetime`."))

    packet_types   = _parse_csv_param(packet_type, "packet_type")
    quantity_types = _parse_csv_param(quantity_type, "quantity_type")
    conveyor_num   = _parse_optional_int(conveyor, "conveyor")

    # does the requested window touch "today"?
    includes_today = (getdate(from_dt) == getdate() or getdate(to_dt) == getdate())

    # compute last completed boundary relative to *now*
    last_boundary = _floor_to_bucket(now_datetime(), BUCKET_MINUTES)

    # Case 1: Entirely before today -> summary only
    if not includes_today:
        rows = _query_summary(from_dt, to_dt, packet_types, quantity_types, conveyor_num)
        return {"message": _format_rows(rows)}

    # Case 2: Includes today but to_datetime <= last boundary -> summary only
    if to_dt <= last_boundary:
        rows = _query_summary(from_dt, to_dt, packet_types, quantity_types, conveyor_num)
        return {"message": _format_rows(rows)}

    # Case 3: Includes today and to_datetime > last boundary -> split
    summary_rows = _query_summary(from_dt, last_boundary, packet_types, quantity_types, conveyor_num)
    tail_rows    = _query_trays(last_boundary, to_dt, packet_types, quantity_types, conveyor_num)

    # merge by (packet_type, quantity_type)
    combined = {}
    for src in (summary_rows, tail_rows):
        for r in src:
            key = (r["packet_type"], r["quantity_type"])
            if key not in combined:
                combined[key] = {
                    "packet_type": r["packet_type"],
                    "quantity_type": r["quantity_type"],
                    "total_milk_litres": 0.0,
                    "total_trays": 0,
                    "total_packets": 0,
                }
            combined[key]["total_milk_litres"] += float(r.get("total_milk_litres") or 0)
            combined[key]["total_trays"]       += int(float(r.get("total_trays") or 0))
            combined[key]["total_packets"]     += int(float(r.get("total_packets") or 0))

    return {"message": list(combined.values())}

# ----------------- helpers -----------------

def _query_summary(from_dt, to_dt, packet_types, quantity_types, conveyor_num):
    where = [
        "s.docstatus < 2",
        "s.run_start_time >= %s",
        "s.run_start_time  < %s",
    ]
    params = [from_dt, to_dt]

    if packet_types:
        where.append(f"s.packet_type IN ({', '.join(['%s'] * len(packet_types))})")
        params.extend(packet_types)
    if quantity_types:
        where.append(f"s.quantity_type IN ({', '.join(['%s'] * len(quantity_types))})")
        params.extend(quantity_types)
    if conveyor_num is not None:
        where.append("s.conveyor_belt_number = %s")
        params.append(conveyor_num)

    sql = f"""
        SELECT
            s.packet_type,
            s.quantity_type,
            COALESCE(SUM(s.total_litre_count), 0)           AS total_milk_litres,
            COALESCE(SUM(s.custom_total_tray_count), 0)     AS total_trays,
            COALESCE(SUM(s.total_packet_count), 0)          AS total_packets
        FROM `tabTraysSummary` s
        WHERE {' AND '.join(where)}
        GROUP BY s.packet_type, s.quantity_type
        ORDER BY s.packet_type, s.quantity_type
    """
    return frappe.db.sql(sql, params, as_dict=True)

def _query_trays(from_dt, to_dt, packet_types, quantity_types, conveyor_num):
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
    if conveyor_num is not None:
        where.append("t.conveyor_belt_number = %s")
        params.append(conveyor_num)

    sql = f"""
        SELECT
            t.packet_type,
            t.quantity_type,
            COALESCE(SUM(t.litres_calculated), 0) AS total_milk_litres,
            COALESCE(COUNT(t.tray_id), 0)         AS total_trays,
            COALESCE(SUM(
                CASE
                    WHEN t.isresync = 0 THEN COALESCE(t.identified_packet_count, 0)
                    WHEN t.isresync = 1 AND COALESCE(t.resync_count, 0) > 0
                        THEN COALESCE(t.resync_count, 0)
                    ELSE COALESCE(t.identified_packet_count, 0)
                END
            ), 0) AS total_packets
        FROM `tabTrays` t
        WHERE {' AND '.join(where)}
        GROUP BY t.packet_type, t.quantity_type
        ORDER BY t.packet_type, t.quantity_type
    """
    return frappe.db.sql(sql, params, as_dict=True)

def _format_rows(rows):
    return [{
        "packet_type": r.get("packet_type"),
        "quantity_type": r.get("quantity_type"),
        "total_milk_litres": float(r.get("total_milk_litres") or 0),
        "total_trays": int(float(r.get("total_trays") or 0)),
        "total_packets": int(float(r.get("total_packets") or 0)),
    } for r in rows]
