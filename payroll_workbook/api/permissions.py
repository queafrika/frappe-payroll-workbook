import frappe
from frappe import _

# enough to open the grid for editing; each action checks its own rights below
required = {
	"Payroll Entry": ["read", "write"],
	"Salary Slip": ["read"],
	"Salary Structure Assignment": ["read"],
	"Additional Salary": ["read"],
	"Employee": ["read"],
	"Salary Structure": ["read"],
	"Salary Component": ["read"],
}

ssa, ads, slip, pe_ = "Salary Structure Assignment", "Additional Salary", "Salary Slip", "Payroll Entry"

# frappe never checks amend, so an amendment needs cancel on the old one and create and submit on the new
action_rights = {
	"ssa_create": [(ssa, "create"), (ssa, "submit")],
	"ssa_amend": [(ssa, "cancel"), (ssa, "create"), (ssa, "submit")],
	"as_create": [(ads, "create"), (ads, "submit")],
	"as_amend": [(ads, "cancel"), (ads, "create"), (ads, "submit")],
	"as_cancel": [(ads, "cancel")],
	"as_disable": [(ads, "write")],
	"pe_add_employee": [(pe_, "write")],
	"pe_remove_employee": [(pe_, "write")],
	"slip_rebuild": [(slip, "delete"), (slip, "create")],
}

lifecycle_rights = {
	"create_slips": [(pe_, "submit"), (slip, "create")],
	"submit_slips": [(slip, "submit")],
	"make_bank_entry": [("Journal Entry", "create")],
	"cancel_run": [(pe_, "cancel")],
	"amend_run": [(pe_, "create")],
	"send_payslips": [(slip, "email"), ("Email Template", "read")],
}


def missing_rights(doc=None):
	missing = []
	for doctype, ptypes in required.items():
		for ptype in ptypes:
			target = doc if (doc and doctype == "Payroll Entry") else None
			if not frappe.has_permission(doctype, ptype, doc=target):
				missing.append({"doctype": doctype, "right": ptype})
	return missing


def lacking(pairs):
	return [
		f"{_(doctype)} {_(ptype)}" for doctype, ptype in pairs if not frappe.has_permission(doctype, ptype)
	]


def missing_for_action(action_type):
	return lacking(action_rights.get(action_type, []))


def lifecycle_permissions():
	return {name: not lacking(pairs) for name, pairs in lifecycle_rights.items()}


def require_lifecycle(name):
	missing = lacking(lifecycle_rights[name])
	if missing:
		frappe.throw(
			_("You need these rights for this step: {0}").format(", ".join(missing)), frappe.PermissionError
		)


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
