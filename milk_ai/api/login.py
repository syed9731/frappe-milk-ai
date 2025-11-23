import frappe
from frappe import _
from frappe.auth import LoginManager


@frappe.whitelist(allow_guest=True)
def custom_login(usr, pwd):
    try:
        # Use Frappe's built-in login manager
        login_manager = LoginManager()
        login_manager.authenticate(user=usr, pwd=pwd)
        login_manager.post_login()
        
        # Get user details including roles
        user_doc = frappe.get_doc("User", usr)
        user_roles = [role.role for role in user_doc.roles]
        
        # Determine user type based on roles (customize these role names as needed)
        user_type = "user"  # default
        if "System Manager" in user_roles:
            user_type = "admin"
        elif "Dashboard Manager" in user_roles:
            user_type = "user"
            
        return {
            "message": "Logged In",
            "user": usr,
            "user_type": user_type,
            "roles": user_roles,
            "full_name": user_doc.full_name
        }
        
    except Exception as e:
        frappe.local.response["http_status_code"] = 401
        return {"message": str(e)}
