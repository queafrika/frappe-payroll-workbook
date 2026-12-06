import frappe
from frappe.utils import flt


def previous_run(pe):
	"""The last submitted run for the same company, frequency and filters."""
	filters = {
		"company": pe.company,
		"payroll_frequency": pe.payroll_frequency,
		"docstatus": 1,
		"salary_slips_submitted": 1,
		"start_date": ["<", pe.start_date],
		"name": ["!=", pe.name],
	}
	for f in ("branch", "department", "designation", "grade"):
		filters[f] = pe.get(f) or ["is", "not set"]
	found = frappe.get_list(
		"Payroll Entry",
		filters=filters,
		fields=["name", "start_date", "end_date"],
		order_by="start_date desc",
		limit_page_length=1,
	)
	return found[0] if found else None


def load_previous(pe, employees):
	prev = previous_run(pe)
	if not prev or not employees:
		return None
	slips = frappe.get_list(
		"Salary Slip",
		filters={"payroll_entry": prev.name, "docstatus": 1, "employee": ["in", employees]},
		fields=["name", "employee", "net_pay", "gross_pay", "total_deduction"],
		limit_page_length=0,
	)
	out = {}
	by_slip = {}
	for s in slips:
		out[s.employee] = {
			"net_pay": flt(s.net_pay),
			"gross_pay": flt(s.gross_pay),
			"total_deduction": flt(s.total_deduction),
			"components": {},
		}
		by_slip[s.name] = s.employee
	if by_slip:
		for d in frappe.get_all(
			"Salary Detail",
			filters={"parent": ["in", list(by_slip)], "parenttype": "Salary Slip"},
			fields=["parent", "salary_component", "amount"],
		):
			comps = out[by_slip[d.parent]]["components"]
			comps[d.salary_component] = flt(comps.get(d.salary_component)) + flt(d.amount)
	return {
		"payroll_entry": prev.name,
		"start_date": str(prev.start_date),
		"end_date": str(prev.end_date),
		"employees": out,
	}
