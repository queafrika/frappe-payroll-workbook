"""Rules for the exceptions panel. Blocking items stop Submit slips; warnings can be acknowledged."""

import frappe
from frappe import _
from frappe.utils import flt, getdate


def item(code, severity, employee, message, column=None):
	return {
		"code": code,
		"severity": severity,
		"employee": employee,
		"message": message,
		"column": column,
		"id": f"{code}:{employee or ''}:{column or ''}",
	}


def run_checks(run, rows, settings, previous=None, acknowledged=None):
	acknowledged = acknowledged or {}
	out = []
	if run.stage == "cancelled":
		return out
	meta = frappe.get_meta("Employee")
	required = [r for r in settings.required_fields if meta.has_field(r["fieldname"])]
	threshold = flt(settings.variance_threshold)

	for r in rows:
		e = run.employees[r.employee]
		emp = r.employee
		if not r.salary_structure or not r.ssa:
			if acknowledged.get(f"no_structure:{emp}:salary_structure") != "Exclusion":
				out.append(
					item(
						"no_structure",
						"Blocking",
						emp,
						_("{0} has no salary structure assignment.").format(e.employee_name),
						"salary_structure",
					)
				)
			continue
		if not r.in_run:
			continue
		if r.error:
			out.append(item("error", "Blocking", emp, _("Cannot calculate pay: {0}").format(r.error)))
			continue

		net = flt(r.v.get("net_pay"))
		gross = flt(r.v.get("gross_pay"))
		if net <= 0:
			out.append(
				item(
					"net_not_positive",
					"Blocking",
					emp,
					_("Net pay is {0}.").format(frappe.format_value(net, "Currency")),
					"net_pay",
				)
			)
		if r.get("out_of_date"):
			out.append(
				item(
					"out_of_date",
					"Blocking",
					emp,
					_("The draft slip does not match the current inputs; apply or rebuild it."),
					"net_pay",
				)
			)
		if e.status in ("Left", "Inactive", "Suspended"):
			out.append(
				item(
					"inactive", "Blocking", emp, _("Status is {0} but still in the run.").format(_(e.status))
				)
			)
		if gross and flt(r.v.get("total_deduction")) > gross * settings.max_deduction_share:
			out.append(
				item(
					"deduction_share",
					"Warning",
					emp,
					_("Deductions are {0}% of gross, above the {1}% limit.").format(
						round(flt(r.v.get("total_deduction")) / gross * 100, 1),
						round(settings.max_deduction_share * 100, 1),
					),
					"total_deduction",
				)
			)
		for f in required:
			if not e.get(f["fieldname"]):
				out.append(
					item(
						f"missing:{f['fieldname']}",
						f.get("severity") or "Warning",
						emp,
						_("{0} is missing.").format(_(f.get("label") or meta.get_label(f["fieldname"]))),
					)
				)
		if not e.salary_mode:
			out.append(item("salary_mode", "Warning", emp, _("Salary mode is blank.")))
		elif e.salary_mode == "Bank" and not e.bank_ac_no:
			out.append(item("bank_account", "Warning", emp, _("Paid by bank but has no account number.")))
		prev = (previous or {}).get("employees", {}).get(emp)
		if prev and threshold and flt(prev["net_pay"]):
			change = (net - flt(prev["net_pay"])) / flt(prev["net_pay"]) * 100
			if abs(change) > threshold:
				out.append(
					item(
						"variance",
						"Warning",
						emp,
						_("Net pay changed {0}% against last month.").format(round(change, 1)),
						"net_pay",
					)
				)
		joined = e.date_of_joining and run.start_date < getdate(e.date_of_joining) <= run.end_date
		left = e.relieving_date and run.start_date <= getdate(e.relieving_date) <= run.end_date
		if joined or left:
			out.append(
				item(
					"joined_left",
					"Info",
					emp,
					_("Joined during the period.") if joined else _("Leaves during the period."),
				)
			)
		pd, wd = flt(r.v.get("payment_days")), flt(r.v.get("working_days"))
		if wd and pd < wd:
			fixed = [
				k[2:]
				for k, t in r.t.items()
				if k.startswith("c:") and t and t.get("k") == "fixed" and not t.get("p") and flt(r.v.get(k))
			]
			out.append(
				item(
					"partial_days",
					"Info",
					emp,
					_("Paid {0} of {1} days.").format(pd, wd)
					+ (" " + _("Not prorated: {0}.").format(", ".join(fixed)) if fixed else ""),
					"payment_days",
				)
			)

	for x in out:
		state = acknowledged.get(x["id"])
		if state and x["severity"] == "Warning":
			x["acknowledged"] = 1
	return out


def blocking(items):
	return [x for x in items if x["severity"] == "Blocking"]
