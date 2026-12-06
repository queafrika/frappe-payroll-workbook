"""How each cell's value was produced, for the hover tooltip.

A trace is a small dict:
  k  kind: formula, fixed, additional, tax, base, total, days, statistical
  f  formula text, c condition text
  v  [[name, value], ...] the variables the formula read
  r  the result
  d  full-cycle amount before proration, p [payment days, working days] when prorated
  a  Additional Salary names feeding the cell
  x  extra numbers, e.g. the tax breakdown
"""

import frappe
from frappe.utils import flt

from payroll_workbook.engine.formula import evaluate, variable_names


def from_preview(slip, passes, result):
	traces = {}
	evaluated = getattr(slip, "_evaluated_components", None) or {}
	struct_rows = {}
	for table in ("earnings", "deductions", "employer_contributions"):
		for row in evaluated.get(table) or []:
			struct_rows[row.salary_component] = (table, row)

	days = [flt(slip.payment_days), flt(slip.total_working_days)]
	tax = getattr(slip, "_component_based_variable_tax", None) or {}

	for component, c in result.components.items():
		table, row = struct_rows.get(component, (c.table, None))
		data = passes.get(table) or passes.get("deductions") or {}
		traces[component] = component_trace(component, c, row, data, days, tax)

	for component, value in result.statistical.items():
		table, row = struct_rows[component]
		data = passes.get(table) or {}
		t = formula_trace(row, data, value)
		t["k"] = "statistical"
		traces[component] = t

	ssa = getattr(slip, "_salary_structure_assignment", None) or {}
	traces["base"] = {
		"k": "base",
		"a": [ssa.get("name")],
		"x": {"from_date": str(ssa.get("from_date") or "")},
	}
	traces["payment_days"] = {
		"k": "days",
		"x": {
			"working_days": flt(slip.total_working_days),
			"payment_days": flt(slip.payment_days),
			"leave_without_pay": flt(slip.leave_without_pay),
			"absent_days": flt(slip.absent_days),
		},
	}
	traces.update(total_traces(result.components, result))
	return traces


def component_trace(component, c, row, data, days, tax):
	if c.additional_salary and not flt(c.default_amount):
		return {"k": "additional", "a": list(c.additional_salary), "r": flt(c.amount), "p": prorate(c, days)}

	if component in tax and not (row and row.formula):
		info = tax[component]
		return {
			"k": "tax",
			"r": flt(c.amount),
			"x": {k: flt(v) for k, v in info.items() if isinstance(v, int | float)},
		}

	if row and row.amount_based_on_formula and row.formula:
		t = formula_trace(row, data, c.amount)
	else:
		t = {"k": "fixed", "r": flt(c.amount), "d": flt(c.default_amount)}
		if row and row.condition:
			t["c"] = row.condition
		t["p"] = prorate(c, days)

	if c.additional_salary:
		t["a"] = list(c.additional_salary)
		t["k"] = "additional"
	return t


def formula_trace(row, data, value):
	names = variable_names(row.formula) + [
		n for n in variable_names(row.condition) if n not in variable_names(row.formula)
	]
	return {
		"k": "formula",
		"f": row.formula,
		"c": row.condition,
		"v": [[n, plain(data.get(n))] for n in names],
		"r": flt(value),
	}


def prorate(c, days):
	if c.depends_on_payment_days and days[1] and days[0] != days[1]:
		return days
	return None


def total_traces(components, result):
	earnings = [[k, flt(c.amount)] for k, c in components.items() if c.table == "earnings"]
	deductions = [[k, flt(c.amount)] for k, c in components.items() if c.table == "deductions"]
	net = [["Gross Pay", flt(result.gross_pay)], ["Total Deductions", -flt(result.total_deduction)]]
	if flt(result.get("total_loan_repayment")):
		net.append(["Loan Repayment", -flt(result.total_loan_repayment)])
	return {
		"gross_pay": {"k": "total", "v": earnings, "r": flt(result.gross_pay)},
		"total_deduction": {"k": "total", "v": deductions, "r": flt(result.total_deduction)},
		"net_pay": {"k": "total", "v": net, "r": flt(result.net_pay)},
	}


def plain(value):
	if isinstance(value, int | float):
		return flt(value, 4)
	if value is None:
		return None
	return str(value)


def from_slip(slip, structure, data_extra=None):
	"""Trace for a saved slip, without recalculating it."""
	components = frappe._dict()
	data = frappe._dict(data_extra or {})
	data.update(
		payment_days=flt(slip.payment_days),
		total_working_days=flt(slip.total_working_days),
		gross_pay=flt(slip.gross_pay),
	)
	for table in ("earnings", "deductions", "employer_contributions"):
		for d in slip[table]:
			c = components.setdefault(
				d.salary_component,
				frappe._dict(
					table=table,
					abbr=d.abbr,
					amount=0,
					default_amount=0,
					additional_salary=[],
					depends_on_payment_days=d.depends_on_payment_days,
				),
			)
			c.amount += flt(d.amount)
			c.default_amount += flt(d.default_amount)
			if d.additional_salary:
				c.additional_salary.append(d.additional_salary)
			if d.abbr:
				data[d.abbr] = flt(data.get(d.abbr)) + flt(d.amount)

	rows = {}
	statistical = {}
	if structure:
		for table in ("earnings", "deductions"):
			for row in structure.get(table):
				rows[row.salary_component] = row
				if row.statistical_component and row.amount_based_on_formula and row.formula:
					try:
						value = evaluate(row.formula, data)
					except Exception:
						continue
					data[row.abbr] = value
					statistical[row.salary_component] = value

	days = [flt(slip.payment_days), flt(slip.total_working_days)]
	traces = {}
	for component, c in components.items():
		traces[component] = component_trace(component, c, rows.get(component), data, days, {})
	for component, value in statistical.items():
		t = formula_trace(rows[component], data, value)
		t["k"] = "statistical"
		traces[component] = t

	result = frappe._dict(
		gross_pay=slip.gross_pay,
		total_deduction=slip.total_deduction,
		net_pay=slip.net_pay,
		total_loan_repayment=slip.get("total_loan_repayment"),
	)
	traces.update(total_traces(components, result))
	return components, statistical, traces, data
