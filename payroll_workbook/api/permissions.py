import frappe
from frappe import _

required = {
	"Payroll Entry": ["read", "write", "submit", "cancel", "amend"],
	"Salary Slip": ["read", "create", "write", "delete", "submit", "print", "email"],
	"Salary Structure Assignment": ["read", "create", "submit", "cancel", "amend"],
	"Additional Salary": ["read", "create", "write", "submit", "cancel", "amend"],
	"Employee": ["read"],
	"Salary Structure": ["read"],
	"Salary Component": ["read"],
	"Email Template": ["read"],
}


def missing_rights(doc=None):
	missing = []
	for doctype, ptypes in required.items():
		for ptype in ptypes:
			target = doc if (doc and doctype == "Payroll Entry") else None
			if not frappe.has_permission(doctype, ptype, doc=target):
				missing.append({"doctype": doctype, "right": ptype})
	return missing


def can_edit(doc=None):
	return not missing_rights(doc)


def require_edit(doc):
	missing = missing_rights(doc)
	if missing:
		frappe.throw(
			_("You need these rights to edit the payroll: {0}").format(
				", ".join(f"{m['doctype']} {m['right']}" for m in missing)
			),
			frappe.PermissionError,
		)


def has_app_permission():
	return frappe.session.user != "Guest" and frappe.has_permission("Payroll Entry", "read")
