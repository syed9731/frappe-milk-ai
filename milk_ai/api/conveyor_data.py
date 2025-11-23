import frappe
from frappe import _


@frappe.whitelist(allow_guest=True)

def get_conveyor_data(conveyor_id=None, from_date=None, to_date=None):
    """Get conveyor belt data for date range"""
    # Your server script logic here
    # Use from_date and to_date to filter data
    return {
        "message": [
            {
                "conveyor_id": "CONV001",
                "status": "Active",
                "packets_per_minute": 45.2,
                "last_activity": "2024-01-15 14:30:00"
            }
        ]
    }
