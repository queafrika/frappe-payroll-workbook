"""Pay inputs from other apps and from spreadsheets, turned into rows the grid stages as normal edits."""

import base64
import csv
import io

import frappe
from frappe import _
from frappe.utils import flt

from payroll_workbook.api.workbook import load_run


@frappe.whitelist(methods=["POST"])
def pull_inputs(payroll_entry: str) -> dict:
	"""Runs every registered input source. Each returns rows of
	{employee, component, amount, recurring, from_date, to_date, source_ref, fields}."""
	run, _settings = load_run(payroll_entry)
	frappe.has_permission("Payroll Entry", "write", payroll_entry, throw=True)
	out, errors = [], []
	for path in frappe.get_hooks("payroll_workbook_input_sources"):
		try:
			rows = frappe.get_attr(path)(run.pe) or []
		except Exception as e:
			frappe.log_error(f"Payroll Workbook input source {path}")
			errors.append({"source": path, "message": frappe.utils.strip_html(str(e))[:300]})
			continue
		for r in rows:
			r = frappe._dict(r)
			if r.employee not in run.employees:
				continue
			current = [
				a for a in run.additional_by_employee.get(r.employee, []) if a.salary_component == r.component
			]
			before = sum(flt(a.amount) for a in current)
			if abs(before - flt(r.amount)) < 0.005:
				continue
			out.append(
				{
					"source": path.rsplit(".", 1)[-1],
					"employee": r.employee,
					"employee_name": run.employees[r.employee].employee_name,
					"component": r.component,
					"before": before,
					"after": flt(r.amount),
					"recurring": 1 if r.recurring else 0,
					"from_date": r.from_date,
					"to_date": r.to_date,
					"source_ref": r.source_ref,
					"fields": r.fields or {},
					"targets": [a.name for a in current],
				}
			)
	return {"rows": out, "errors": errors, "sources": frappe.get_hooks("payroll_workbook_input_sources")}


@frappe.whitelist(methods=["POST"])
def parse_import(payroll_entry: str, filename: str, content: str) -> dict:
	"""Reads an .xlsx or .csv with Staff ID plus component columns; matching is by Staff ID."""
	run, _settings = load_run(payroll_entry)
	data = base64.b64decode(content.split(",", 1)[-1])
	if filename.lower().endswith(".xlsx"):
		from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

		table = read_xlsx_file_from_attached_file(fcontent=data)
	else:
		table = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
	table = [r for r in table if any(str(c or "").strip() for c in r)]
	if not table:
		frappe.throw(_("The file is empty."))
	head = [str(h or "").strip() for h in table[0]]
	lowered = [h.lower() for h in head]
	id_col = next(
		(i for i, h in enumerate(lowered) if h in ("staff id", "employee", "employee id", "id")), None
	)
	if id_col is None:
		frappe.throw(_("The first row needs a Staff ID column."))

	components = {c.lower(): c for c in frappe.get_all("Salary Component", pluck="name")}
	abbrs = {
		c.salary_component_abbr.lower(): c.name
		for c in frappe.get_all("Salary Component", fields=["name", "salary_component_abbr"])
		if c.salary_component_abbr
	}
	columns, unknown = {}, []
	for i, h in enumerate(lowered):
		if i == id_col or not h or h in ("staff name", "employee name", "salary structure"):
			continue
		if h == "base":
			columns[i] = "base"
		elif h in components or h in abbrs:
			columns[i] = "c:" + (components.get(h) or abbrs[h])
		else:
			unknown.append(head[i])

	cells, missing = [], []
	for r in table[1:]:
		emp = str(r[id_col] or "").strip()
		if emp not in run.employees:
			missing.append(emp)
			continue
		for i, key in columns.items():
			if i < len(r) and str(r[i] if r[i] is not None else "").strip() != "":
				cells.append({"employee": emp, "key": key, "value": flt(r[i])})
	return {"cells": cells, "unknown_columns": unknown, "unknown_employees": missing}
