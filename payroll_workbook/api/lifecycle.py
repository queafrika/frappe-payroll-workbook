"""Stage changes, each wrapping the Payroll Entry's own method so the slips match the grid."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime

from payroll_workbook.api import lock
from payroll_workbook.api.permissions import require_edit, require_lifecycle
from payroll_workbook.api.workbook import acknowledgements, build, load_run
from payroll_workbook.engine.checks import blocking, run_checks
from payroll_workbook.engine.run import get_stage


def get_pe(payroll_entry, step=None):
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	require_edit(pe)
	if step:
		require_lifecycle(step)
	lock.require(payroll_entry)
	return pe


@frappe.whitelist(methods=["POST"])
def create_slips(payroll_entry: str) -> dict:
	"""Submitting the Payroll Entry makes HRMS create the draft slips; above 30 it queues them."""
	pe = get_pe(payroll_entry, "create_slips")
	if pe.docstatus != 0:
		frappe.throw(_("Salary slips were already created for this run."))
	if not pe.employees:
		frappe.throw(_("This run has no employees. Get employees first."))
	pe.submit()
	pe.reload()
	return progress(payroll_entry)


@frappe.whitelist(methods=["POST"])
def submit_slips(payroll_entry: str) -> dict:
	pe = get_pe(payroll_entry, "submit_slips")
	if get_stage(pe) != "slips_created":
		frappe.throw(_("There are no draft slips to submit."))
	run, settings = load_run(payroll_entry)
	_builder, rows, previous, _missing = build(run, settings)
	stops = blocking(run_checks(run, rows, settings, previous, acknowledgements(payroll_entry)))
	if stops:
		frappe.throw(
			_("Fix these first:")
			+ "<br>"
			+ "<br>".join(f"{x['employee']}: {x['message']}" for x in stops[:20]),
			title=_("Blocking exceptions"),
		)
	pe.submit_salary_slips()
	return progress(payroll_entry)


@frappe.whitelist(methods=["POST"])
def make_bank_entry(payroll_entry: str) -> dict:
	pe = get_pe(payroll_entry, "make_bank_entry")
	if get_stage(pe) != "slips_submitted":
		frappe.throw(_("Submit the salary slips before making the bank entry."))
	je = pe.make_bank_entry()
	return {"journal_entry": je.name if je else None}


@frappe.whitelist()
def progress(payroll_entry: str) -> dict:
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("read")
	counts = {0: 0, 1: 0}
	for status in frappe.get_all(
		"Salary Slip", filters={"payroll_entry": pe.name, "docstatus": ["!=", 2]}, pluck="docstatus"
	):
		counts[status] += 1
	return {
		"stage": get_stage(pe),
		"status": pe.status,
		"employees": len(pe.employees),
		"draft_slips": counts[0],
		"submitted_slips": counts[1],
		"error_message": pe.error_message,
	}


@frappe.whitelist()
def cancel_preview(payroll_entry: str) -> dict:
	"""What cancelling will undo, for the confirmation."""
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("cancel")
	journal_entries = frappe.get_all(
		"Journal Entry Account",
		filters={"reference_type": "Payroll Entry", "reference_name": pe.name, "docstatus": 1},
		pluck="parent",
		distinct=True,
	)
	slips = frappe.get_all(
		"Salary Slip",
		filters={"payroll_entry": pe.name, "docstatus": ["!=", 2]},
		fields=["name", "docstatus"],
	)
	return {
		"slips": len(slips),
		"submitted_slips": len([s for s in slips if s.docstatus == 1]),
		"journal_entries": journal_entries,
		"queued": len(slips) > 50,
	}


@frappe.whitelist(methods=["POST"])
def cancel_run(payroll_entry: str) -> dict:
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("cancel")
	if pe.docstatus != 1:
		frappe.throw(_("Only a submitted Payroll Entry can be cancelled."))
	pe.cancel()
	return progress(payroll_entry)


@frappe.whitelist(methods=["POST"])
def amend_run(payroll_entry: str) -> str:
	"""Creates the amended draft Payroll Entry and gets its employees again."""
	old = frappe.get_doc("Payroll Entry", payroll_entry)
	old.check_permission("read")
	require_lifecycle("amend_run")
	if old.docstatus != 2:
		frappe.throw(_("Cancel this payroll before amending it."))
	existing = frappe.db.get_value(
		"Payroll Entry", {"amended_from": old.name, "docstatus": ["!=", 2]}, "name"
	)
	if existing:
		return existing
	doc = frappe.copy_doc(old)
	doc.amended_from = old.name
	doc.docstatus = 0
	for f in ("salary_slips_created", "salary_slips_submitted", "error_message"):
		doc.set(f, 0 if f != "error_message" else "")
	if doc.meta.has_field("pw_review_deadline"):
		doc.pw_review_deadline = None
	doc.insert()
	doc.fill_employee_details()
	doc.save()
	return doc.name


def set_review_deadline(payroll_entry, hours):
	if not cint(hours):
		return None
	deadline = add_to_date(now_datetime(), hours=cint(hours))
	frappe.db.set_value("Payroll Entry", payroll_entry, "pw_review_deadline", deadline, update_modified=False)
	return deadline
