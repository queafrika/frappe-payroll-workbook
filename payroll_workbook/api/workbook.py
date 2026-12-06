import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, nowdate

from payroll_workbook.api import lock
from payroll_workbook.api.permissions import lifecycle_permissions, missing_rights
from payroll_workbook.engine import planner
from payroll_workbook.engine.cache import build_cache
from payroll_workbook.engine.checks import run_checks
from payroll_workbook.engine.preview import preview_employee
from payroll_workbook.engine.run import Run, stage_labels
from payroll_workbook.engine.settings import get_settings, public_settings
from payroll_workbook.engine.variance import load_previous
from payroll_workbook.engine.workbook import Builder, totals

chunk_size = 25


def parse(value):
	if isinstance(value, str):
		return json.loads(value) if value else None
	return value


def extra_fields(settings):
	fields = [r["fieldname"] for r in settings.required_fields]
	for policy in (settings.get("password_policy"), settings.get("password_fallback")):
		fields += field_names(policy)
	return fields


def field_names(template):
	import string

	return [f for _x, f, _y, _z in string.Formatter().parse(template or "") if f]


def load_run(payroll_entry):
	pe_company = frappe.db.get_value("Payroll Entry", payroll_entry, "company")
	if not pe_company:
		frappe.throw(_("Payroll Entry {0} not found.").format(payroll_entry), frappe.DoesNotExistError)
	settings = get_settings(pe_company)
	return Run(payroll_entry, extra_employee_fields=extra_fields(settings)), settings


def acknowledgements(payroll_entry):
	out = {}
	if not frappe.has_permission("Payroll Workbook Note", "read"):
		return out
	for n in frappe.get_list(
		"Payroll Workbook Note",
		filters={
			"payroll_entry": payroll_entry,
			"kind": ["in", ["Acknowledgement", "Exclusion"]],
			"resolved": 0,
		},
		fields=["exception_code", "kind"],
		limit_page_length=0,
	):
		out[n.exception_code] = n.kind
	return out


def header(run, rows):
	pe = run.pe
	in_run = [r for r in rows if r.in_run]
	t = totals(rows)
	return {
		"name": pe.name,
		"docstatus": pe.docstatus,
		"stage": run.stage,
		"stage_label": _(stage_labels[run.stage]),
		"locked": run.locked,
		"company": pe.company,
		"currency": pe.currency,
		"start_date": cstr(pe.start_date),
		"end_date": cstr(pe.end_date),
		"posting_date": cstr(pe.posting_date),
		"payroll_frequency": pe.payroll_frequency,
		"branch": pe.branch,
		"department": pe.department,
		"designation": pe.designation,
		"employee_count": len(in_run) if rows else len(run.run_employees),
		"gross_pay": flt(t.get("gross_pay")),
		"total_deduction": flt(t.get("total_deduction")),
		"net_pay": flt(t.get("net_pay")),
		"review_deadline": cstr(pe.get("pw_review_deadline") or ""),
		"amended_from": pe.amended_from,
		"error_message": pe.get("error_message"),
		"has_slips": bool(run.slips),
		"slip_count": len(run.slips),
	}


def other_drafts(pe):
	filters = {
		"company": pe.company,
		"docstatus": 0,
		"start_date": pe.start_date,
		"end_date": pe.end_date,
		"name": ["!=", pe.name],
	}
	for f in ("branch", "department", "designation"):
		filters[f] = pe.get(f) or ["is", "not set"]
	return frappe.get_list("Payroll Entry", filters=filters, pluck="name")


def readable_list(doctype, **kw):
	"""A lookup list, or nothing when the user may not read the doctype."""
	if not frappe.has_permission(doctype, "read"):
		return []
	return frappe.get_list(doctype, **kw)


def lookups(run):
	pe = run.pe
	structure_filters = {"docstatus": 1, "is_active": "Yes", "company": pe.company}
	if not pe.salary_slip_based_on_timesheet:
		structure_filters["payroll_frequency"] = pe.payroll_frequency
	return {
		"structures": readable_list(
			"Salary Structure", filters=structure_filters, pluck="name", order_by="name"
		),
		"tax_slabs": readable_list(
			"Income Tax Slab", filters={"docstatus": 1, "disabled": 0, "currency": pe.currency}, pluck="name"
		),
		"components": readable_list(
			"Salary Component",
			filters={"disabled": 0},
			fields=["name", "type", "salary_component_abbr as abbr", "statistical_component"],
			order_by="name",
		),
	}


def additional_info(run):
	out = {}
	for a in run.additional.values():
		out[a.name] = {
			"component": a.salary_component,
			"amount": flt(a.amount),
			"is_recurring": a.is_recurring,
			"payroll_date": cstr(a.payroll_date or ""),
			"from_date": cstr(a.from_date or ""),
			"to_date": cstr(a.to_date or ""),
			"overwrite": a.overwrite,
			"ref_doctype": a.ref_doctype,
			"ref_docname": a.ref_docname,
			"source": a.get("pw_source"),
			"source_ref": a.get("pw_source_ref"),
		}
	return out


def compute_previews(run, employees, overrides=None):
	overrides = overrides or {}
	if run.stage not in ("draft", "slips_created"):
		return {}
	wanted = [e for e in employees if run.employees[e].in_run or overrides.get(e)]
	with build_cache(run.pe, wanted):
		return {e: preview_employee(run.pe, e, overrides.get(e)) for e in wanted}


def build(run, settings, employees=None, overrides=None, previews=None):
	missing = missing_rights(run.pe)
	previous = load_previous(run.pe, run.employee_names) if settings.enable_variance else None
	if previews is None:
		previews = compute_previews(run, employees or run.employee_names, overrides)
	builder = Builder(run, settings, previews, previous, can_edit=not missing, overrides=overrides)
	rows = builder.rows(employees)
	return builder, rows, previous, missing


@frappe.whitelist()
def get_workbook(payroll_entry: str, background: int = 1) -> dict:
	run, settings = load_run(payroll_entry)
	missing = missing_rights(run.pe)
	editable = not missing and not run.locked
	holder = lock.take(payroll_entry) if editable else None

	big = len(run.employee_names) > cint(settings.background_threshold or 200)
	if big and cint(background) and run.stage in ("draft", "slips_created") and not frappe.flags.in_test:
		request_id = frappe.generate_hash(length=10)
		frappe.enqueue(
			"payroll_workbook.api.workbook.build_in_background",
			queue="long",
			timeout=1800,
			payroll_entry=payroll_entry,
			user=frappe.session.user,
			request_id=request_id,
		)
		payload = base_payload(run, settings, [], None, missing, holder)
		payload["pending"] = {"request_id": request_id, "total": len(run.employee_names)}
		return payload

	builder, rows, previous, missing = build(run, settings)
	payload = base_payload(run, settings, rows, previous, missing, holder)
	payload["columns"] = builder.columns(rows)
	payload["rows"] = rows
	payload["exceptions"] = run_checks(run, rows, settings, previous, acknowledgements(payroll_entry))
	return payload


def base_payload(run, settings, rows, previous, missing, holder):
	return {
		"header": header(run, rows),
		"settings": public_settings(settings),
		"permissions": {"missing": missing, "can_edit": not missing, "steps": lifecycle_permissions()},
		"lock": holder
		and {
			"mine": holder["user"] == frappe.session.user,
			"user": holder["user"],
			"full_name": holder.get("full_name"),
		},
		"previous": previous and {k: previous[k] for k in ("payroll_entry", "start_date", "end_date")},
		"lookups": lookups(run),
		"additional": additional_info(run),
		"other_drafts": other_drafts(run.pe),
		"hrms_emails_on_submit": cint(
			frappe.db.get_single_value("Payroll Settings", "email_salary_slip_to_employee")
		),
		"columns": [],
		"rows": [],
		"exceptions": [],
		"notes": notes_for(run.pe.name, settings),
	}


def notes_for(payroll_entry, settings):
	if not settings.enable_notes or not frappe.has_permission("Payroll Workbook Note", "read"):
		return []
	return frappe.get_list(
		"Payroll Workbook Note",
		filters={"payroll_entry": payroll_entry, "kind": "Note"},
		fields=[
			"name",
			"employee",
			"employee_name",
			"column_key",
			"content",
			"resolved",
			"owner",
			"creation",
		],
		order_by="creation desc",
		limit_page_length=0,
	)


def build_in_background(payroll_entry, user, request_id):
	frappe.set_user(user)
	run, settings = load_run(payroll_entry)
	previous = load_previous(run.pe, run.employee_names) if settings.enable_variance else None
	missing = missing_rights(run.pe)
	builder = Builder(run, settings, {}, previous, can_edit=not missing)
	all_rows = []
	names = run.employee_names
	for i in range(0, len(names), chunk_size):
		chunk = names[i : i + chunk_size]
		builder.previews = compute_previews(run, chunk)
		rows = builder.rows(chunk)
		all_rows += rows
		frappe.publish_realtime(
			"payroll_workbook_rows",
			{"request_id": request_id, "rows": rows, "done": len(all_rows), "total": len(names)},
			user=user,
		)
	frappe.publish_realtime(
		"payroll_workbook_rows",
		{
			"request_id": request_id,
			"finished": 1,
			"columns": builder.columns(all_rows),
			"header": header(run, all_rows),
			"exceptions": run_checks(run, all_rows, settings, previous, acknowledgements(payroll_entry)),
		},
		user=user,
	)


@frappe.whitelist(methods=["POST"])
def preview_rows(payroll_entry: str, employees: str | list, staged_changes: str | list | None = None) -> dict:
	"""Recalculates the listed rows with staged changes applied. Saves nothing."""
	employees = parse(employees) or []
	changes = [c for c in (parse(staged_changes) or []) if c.get("employee") in employees]
	run, settings = load_run(payroll_entry)
	employees = [e for e in employees if e in run.employees]
	p = planner.plan(run, changes)
	builder, rows, previous, _missing = build(run, settings, employees, p.overrides)
	return {
		"rows": rows,
		"columns": builder.columns(rows),
		"errors": p.errors,
		"exceptions": run_checks(run, rows, settings, previous, acknowledgements(payroll_entry)),
	}


@frappe.whitelist(methods=["POST"])
def plan_changes(payroll_entry: str, changes: str | list) -> dict:
	"""What Apply would do, for the Review dialog, with each employee's old and new net pay."""
	changes = parse(changes) or []
	run, _settings = load_run(payroll_entry)
	p = planner.plan(run, changes)
	employees = p.employees
	old = {}
	if run.stage == "slips_created":
		old = {e: flt(run.slips[e].net_pay) for e in employees if e in run.slips}
	missing_old = [e for e in employees if e not in old and run.employees[e].in_run]
	for e in missing_old:
		res = preview_employee(run.pe, e)
		old[e] = None if res.error else res.net_pay
	new = {}
	for e in employees:
		res = preview_employee(run.pe, e, p.overrides.get(e))
		new[e] = {"net_pay": None if res.error else res.net_pay, "error": res.error}
	return {
		"actions": [a for a in p.actions],
		"summary": planner.summary(p),
		"errors": p.errors,
		"net": [
			{
				"employee": e,
				"employee_name": run.employees[e].employee_name,
				"old": old.get(e),
				"new": new[e]["net_pay"],
				"error": new[e]["error"],
			}
			for e in employees
		],
	}


@frappe.whitelist()
def new_run_defaults(company: str | None = None) -> dict:
	from hrms.payroll.doctype.payroll_entry.payroll_entry import get_start_end_dates

	company = (
		company
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
	)
	companies = frappe.get_list("Company", pluck="name")
	if company not in companies:
		company = companies[0] if companies else None
	out = {
		"companies": companies,
		"company": company,
		"posting_date": nowdate(),
		"payroll_frequency": "Monthly",
	}
	if company:
		c = frappe.get_cached_value(
			"Company",
			company,
			["default_currency", "default_payroll_payable_account", "cost_center"],
			as_dict=True,
		)
		out.update(
			currency=c.default_currency,
			payroll_payable_account=c.default_payroll_payable_account,
			cost_center=c.cost_center,
		)
		out["payment_account"] = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Bank", "is_group": 0}, "name"
		)
		try:
			dates = get_start_end_dates("Monthly", nowdate(), company)
			out.update(start_date=cstr(dates.start_date), end_date=cstr(dates.end_date))
		except Exception:
			pass
	return out


@frappe.whitelist()
def period_dates(payroll_frequency: str, start_date: str, company: str | None = None) -> dict:
	from hrms.payroll.doctype.payroll_entry.payroll_entry import get_start_end_dates

	dates = get_start_end_dates(payroll_frequency, start_date, company)
	return {"start_date": cstr(dates.start_date), "end_date": cstr(dates.end_date)}


@frappe.whitelist()
def check_open_runs(
	company: str,
	start_date: str,
	end_date: str,
	branch: str | None = None,
	department: str | None = None,
	designation: str | None = None,
) -> list:
	pe = frappe._dict(
		company=company,
		start_date=start_date,
		end_date=end_date,
		branch=branch,
		department=department,
		designation=designation,
		name="",
	)
	return other_drafts(pe)


@frappe.whitelist(methods=["POST"])
def create_payroll_entry(values: str | dict) -> str:
	"""Inserts the Payroll Entry, gets its employees and returns its name."""
	values = frappe._dict(parse(values))
	company = values.company
	pe = frappe.new_doc("Payroll Entry")
	pe.update(
		{
			"company": company,
			"posting_date": values.posting_date or nowdate(),
			"payroll_frequency": values.payroll_frequency or "Monthly",
			"start_date": values.start_date,
			"end_date": values.end_date,
			"currency": values.currency or frappe.get_cached_value("Company", company, "default_currency"),
			"exchange_rate": 1,
			"branch": values.branch,
			"department": values.department,
			"designation": values.designation,
			"payroll_payable_account": values.payroll_payable_account,
			"payment_account": values.payment_account,
			"cost_center": values.cost_center or frappe.get_cached_value("Company", company, "cost_center"),
		}
	)
	pe.insert()
	pe.fill_employee_details()
	pe.save()
	return pe.name


@frappe.whitelist()
def desk_settings(company: str) -> dict:
	s = get_settings(company)
	return {"open_after_create": s.open_after_create}


@frappe.whitelist(methods=["POST"])
def get_employees(payroll_entry: str) -> dict:
	"""Runs the Payroll Entry's own Get Employees on a draft run."""
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("write")
	if pe.docstatus != 0:
		frappe.throw(_("Employees can only be fetched while the Payroll Entry is a draft."))
	pe.fill_employee_details()
	pe.save()
	return {"count": len(pe.employees)}


def today():
	return getdate(nowdate())
