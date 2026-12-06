import frappe
from frappe import _
from frappe.utils import cint


@frappe.whitelist(methods=["POST"])
def add_note(
	payroll_entry: str, content: str, employee: str | None = None, column_key: str | None = None
) -> dict:
	frappe.has_permission("Payroll Entry", "read", payroll_entry, throw=True)
	doc = frappe.get_doc(
		{
			"doctype": "Payroll Workbook Note",
			"payroll_entry": payroll_entry,
			"employee": employee,
			"column_key": column_key,
			"kind": "Note",
			"content": content,
		}
	)
	doc.insert()
	return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def resolve_note(name: str, resolved: int = 1) -> dict:
	doc = frappe.get_doc("Payroll Workbook Note", name)
	doc.resolved = cint(resolved)
	doc.save()
	return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def acknowledge(payroll_entry: str, exception_id: str, note: str, kind: str = "Acknowledgement") -> None:
	"""A warning acknowledged with a note, or an unassigned employee excluded from the run."""
	frappe.has_permission("Payroll Entry", "write", payroll_entry, throw=True)
	if kind not in ("Acknowledgement", "Exclusion"):
		frappe.throw(_("Unknown kind {0}.").format(kind))
	if not (note or "").strip():
		frappe.throw(_("Add a note saying why."))
	parts = exception_id.split(":")
	employee = parts[-2] if len(parts) >= 3 else None
	frappe.get_doc(
		{
			"doctype": "Payroll Workbook Note",
			"payroll_entry": payroll_entry,
			"employee": employee or None,
			"kind": kind,
			"exception_code": exception_id,
			"content": note,
		}
	).insert()


@frappe.whitelist()
def change_history(payroll_entry: str, employee: str | None = None) -> list:
	filters = {"payroll_entry": payroll_entry}
	if employee:
		filters["employee"] = employee
	return frappe.get_list(
		"Payroll Workbook Change Log",
		filters=filters,
		fields=[
			"name",
			"creation",
			"owner",
			"employee",
			"employee_name",
			"component",
			"action",
			"old_value",
			"new_value",
			"document_type",
			"document_name",
			"note",
			"batch",
		],
		order_by="creation desc",
		limit_page_length=500,
	)
