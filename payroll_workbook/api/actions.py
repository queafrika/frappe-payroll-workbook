import frappe
from frappe import _
from frappe.utils import cstr, flt

from payroll_workbook.api import lock
from payroll_workbook.api.permissions import require_edit
from payroll_workbook.api.workbook import acknowledgements, build, load_run, parse
from payroll_workbook.engine import planner
from payroll_workbook.engine.checks import run_checks
from payroll_workbook.engine.preview import slip_args

ssa_copy_fields = (
	"salary_structure",
	"income_tax_slab",
	"payroll_payable_account",
	"variable",
	"currency",
	"company",
)


@frappe.whitelist(methods=["POST"])
def apply_changes(payroll_entry: str, changes: str | list) -> dict:
	"""Commits staged changes in one transaction: all succeed or none do."""
	changes = parse(changes) or []
	run, settings = load_run(payroll_entry)
	require_edit(run.pe)
	lock.require(payroll_entry)

	p = planner.plan(run, changes)
	if p.errors:
		return {"ok": False, "errors": p.errors}

	conflicts = find_conflicts(p, changes)
	if conflicts:
		builder, rows, *_rest = build(run, settings, conflicts)
		return {
			"ok": False,
			"conflicts": conflicts,
			"rows": rows,
			"errors": [
				{"employee": e, "message": _("Changed by someone else since you loaded it; reloaded.")}
				for e in conflicts
			],
		}

	batch = frappe.generate_hash(length=10)
	log = []
	frappe.db.savepoint("pw_apply")
	try:
		execute(run, p, log)
	except Exception as e:
		frappe.db.rollback(save_point="pw_apply")
		frappe.clear_messages()
		return {
			"ok": False,
			"errors": [
				{
					"message": _("Nothing was saved. {0}").format(
						frappe.utils.strip_html(str(e)) or e.__class__.__name__
					)
				}
			],
		}

	if settings.enable_change_log:
		write_log(run.pe.name, batch, log)

	frappe.clear_messages()
	run, settings = load_run(payroll_entry)
	employees = [e for e in p.employees if e in run.employees]
	builder, rows, previous, _missing = build(run, settings, employees)
	exceptions = run_checks(run, rows, settings, previous, acknowledgements(payroll_entry))
	frappe.publish_realtime(
		"payroll_workbook_changed",
		{"payroll_entry": payroll_entry, "employees": employees, "by": frappe.session.user},
		doctype="Payroll Entry",
		docname=payroll_entry,
	)
	return {
		"ok": True,
		"rows": rows,
		"columns": builder.columns(rows),
		"batch": batch,
		"exceptions": exceptions,
		"removed": [a.employee for a in p.actions if a.type == "pe_remove_employee"],
	}


def find_conflicts(p, changes):
	loaded = {}
	for c in changes:
		for k, v in (c.get("mods") or {}).items():
			loaded.setdefault(k, v)
	out = []
	for a in p.actions:
		if not a.get("name") or a.type in ("pe_add_employee", "pe_remove_employee"):
			continue
		key = f"{a.doctype}:{a.name}"
		if key not in loaded:
			continue
		current = cstr(frappe.db.get_value(a.doctype, a.name, "modified"))
		if current != loaded[key] and a.employee not in out:
			out.append(a.employee)
	return out


def execute(run, p, log):
	rebuild = [a for a in p.actions if a.type == "slip_rebuild"]
	for a in rebuild:
		frappe.delete_doc("Salary Slip", a.name)

	for a in p.actions:
		if a.type == "slip_rebuild":
			continue
		doc = globals()[f"do_{a.type}"](run, a)
		log.append(entry(a, doc))

	for a in rebuild:
		slip = frappe.get_doc(slip_args(run.pe, a.employee))
		carry_email_status(run.slips.get(a.employee), slip)
		slip.insert()
		log.append(entry(a, slip, action="Rebuilt"))


def carry_email_status(old, slip):
	if not old:
		return
	for f in ("pw_draft_sent_on", "pw_sent_to", "pw_send_count"):
		if old.get(f) and slip.meta.has_field(f):
			slip.set(f, old.get(f))


def do_ssa_create(run, a):
	doc = frappe.new_doc("Salary Structure Assignment")
	if a.get("copy_from"):
		source = frappe.get_doc("Salary Structure Assignment", a.copy_from)
		for f in ssa_copy_fields:
			doc.set(f, source.get(f))
	doc.employee = a.employee
	doc.company = run.pe.company
	doc.currency = doc.currency or run.pe.currency
	doc.payroll_payable_account = doc.payroll_payable_account or run.pe.payroll_payable_account
	doc.update(a["values"])
	doc.insert()
	doc.submit()
	a.result = "Created"
	return doc


def do_ssa_amend(run, a):
	old = frappe.get_doc("Salary Structure Assignment", a.name)
	old.cancel()
	doc = amended_copy(old)
	doc.update(a["values"])
	for k, v in (a.get("fields") or {}).items():
		if doc.meta.has_field(k):
			doc.set(k, v)
	doc.insert()
	doc.submit()
	a.result = "Amended"
	return doc


def do_as_create(run, a):
	doc = frappe.new_doc("Additional Salary")
	doc.employee = a.employee
	doc.company = run.pe.company
	doc.currency = run.pe.currency
	values = dict(a["values"])
	if not doc.meta.has_field("pw_source"):
		values.pop("pw_source", None)
		values.pop("pw_source_ref", None)
	doc.update(values)
	for k, v in (a.get("fields") or {}).items():
		if doc.meta.has_field(k):
			doc.set(k, v)
	doc.insert()
	doc.submit()
	a.result = "Created"
	return doc


def do_as_amend(run, a):
	old = frappe.get_doc("Additional Salary", a.name)
	old.cancel()
	doc = amended_copy(old)
	doc.update(a["values"])
	for k, v in (a.get("fields") or {}).items():
		if doc.meta.has_field(k):
			doc.set(k, v)
	doc.insert()
	doc.submit()
	a.result = "Amended"
	return doc


def do_as_cancel(run, a):
	doc = frappe.get_doc("Additional Salary", a.name)
	doc.cancel()
	a.result = "Cancelled"
	return doc


def do_as_disable(run, a):
	doc = frappe.get_doc("Additional Salary", a.name)
	doc.disabled = 1
	doc.save()
	a.result = "Disabled"
	return doc


def do_pe_add_employee(run, a):
	pe = frappe.get_doc("Payroll Entry", run.pe.name)
	e = run.employees[a.employee]
	if not any(r.employee == a.employee for r in pe.employees):
		pe.append(
			"employees",
			{
				"employee": a.employee,
				"employee_name": e.employee_name,
				"department": e.department,
				"designation": e.designation,
			},
		)
		pe.save()
	a.result = "Added to run"
	return pe


def do_pe_remove_employee(run, a):
	pe = frappe.get_doc("Payroll Entry", run.pe.name)
	pe.set("employees", [r for r in pe.employees if r.employee != a.employee])
	pe.save()
	a.result = "Removed from run"
	return pe


def amended_copy(old):
	doc = frappe.copy_doc(old)
	doc.amended_from = old.name
	doc.docstatus = 0
	return doc


def entry(a, doc, action=None):
	return {
		"employee": a.employee,
		"component": a.get("component") or (a.get("values") or {}).get("salary_component"),
		"action": action or a.get("result"),
		"old_value": fmt(a.get("old")),
		"new_value": fmt(a.get("new")),
		"document_type": doc.doctype,
		"document_name": doc.name,
		"note": a.get("note"),
	}


def fmt(value):
	if value is None:
		return None
	if isinstance(value, int | float):
		return cstr(flt(value, 2))
	return cstr(value)


def write_log(payroll_entry, batch, log):
	for item in log:
		doc = frappe.get_doc(
			{"doctype": "Payroll Workbook Change Log", "payroll_entry": payroll_entry, "batch": batch, **item}
		)
		# the audit trail is written by the app, never edited by users
		doc.insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def assign_structure(
	payroll_entry: str,
	employee: str,
	salary_structure: str,
	base: float,
	from_date: str | None = None,
	income_tax_slab: str | None = None,
) -> dict:
	"""Creates a Salary Structure Assignment from the grid in one step."""
	change = {
		"id": "assign",
		"kind": "structure",
		"employee": employee,
		"salary_structure": salary_structure,
		"base": base,
		"from_date": from_date,
		"income_tax_slab": income_tax_slab,
	}
	return apply_changes(payroll_entry, [change])
