import frappe
from frappe.utils.data import cint

@frappe.whitelist(allow_guest=True)
def get_tray_detections(conveyor_belt_number=None, tray_id=None, limit_start=0, limit_page_length=20):
    DOCTYPE = "Trays"  # ← based on your traceback
    # Ask for everything we *want*...
    desired_fields = [
        "name",
        "conveyor_belt_number",
        "identified_color",
        "type",
        "frame_image",
        "isresync",
        "tray_id",
        "identified_packet_count",
        "time_of_detection",
        "color_percentage_info",
        # "description",  # <-- removed; will re-add only if it exists
        "modified",
    ]

    # ...but include only what actually exists on the DocType
    meta = frappe.get_meta(DOCTYPE)
    existing_fieldnames = {df.fieldname for df in meta.fields} | {"name", "modified"}
    safe_fields = [f for f in desired_fields if f in existing_fieldnames]

    filters = {}
    if conveyor_belt_number:
        filters["conveyor_belt_number"] = cint(conveyor_belt_number)
    if tray_id:
        filters["tray_id"] = cint(tray_id)

    rows = frappe.get_all(
        DOCTYPE,
        fields=safe_fields,
        filters=filters,
        order_by="time_of_detection desc, modified desc",
        limit_start=cint(limit_start),
        limit_page_length=cint(limit_page_length),
    )
    return {"msg": "success", "count": len(rows), "data": rows, "fields": safe_fields}
    
    
@frappe.whitelist(allow_guest=True)
def get_line_counts(assembly_line=None, machine_id=None, limit_start=0, limit_page_length=20):
    DOCTYPE = "OpticalCount"  # 👈 change if your DocType name differs

    desired_fields = [
        "name",
        "assembly_line",
        "machine_id",
        "from_time",
        "to_time",
        "counted_packets",
        "derived_count",
        "modified",
    ]

    # Ensure fields exist in the DocType
    meta = frappe.get_meta(DOCTYPE)
    existing_fieldnames = {df.fieldname for df in meta.fields} | {"name", "modified"}
    safe_fields = [f for f in desired_fields if f in existing_fieldnames]

    filters = {}
    if assembly_line:
        filters["assembly_line"] = cint(assembly_line)
    if machine_id:
        filters["machine_id"] = cint(machine_id)

    rows = frappe.get_all(
        DOCTYPE,
        fields=safe_fields,
        filters=filters,
        order_by="to_time desc, modified desc",
        limit_start=cint(limit_start),
        limit_page_length=cint(limit_page_length),
    )

    return {"msg": "success", "count": len(rows), "fields": safe_fields, "data": rows}

