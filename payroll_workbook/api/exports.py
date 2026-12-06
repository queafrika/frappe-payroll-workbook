import csv
import datetime
import io

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_last_day, getdate

from payroll_workbook.api.workbook import build, load_run, parse

numeric_skip = ("employee", "employee_name", "salary_structure", "email")


def view_rows(payroll_entry, column_keys=None, row_ids=None):
	run, settings = load_run(payroll_entry)
	builder, rows, *_rest = build(run, settings)
	columns = builder.columns(rows)
	by_key = {c["key"]: c for c in columns}
	if column_keys:
		columns = [by_key[k] for k in column_keys if k in by_key]
	if row_ids:
		order = {e: i for i, e in enumerate(row_ids)}
		rows = sorted([r for r in rows if r.employee in order], key=lambda r: order[r.employee])
	return run, settings, columns, rows


def cell(r, key):
	if key in ("employee", "employee_name", "salary_structure"):
		return r.get(key) or ("None" if key == "salary_structure" else "")
	if key == "email":
		return r.get("email") or ""
	v = r.v.get(key)
	return flt(v, 2) if isinstance(v, int | float) else v


@frappe.whitelist(methods=["POST", "GET"])
def export_xlsx(
	payroll_entry: str,
	columns: str | list | None = None,
	rows: str | list | None = None,
	group_by: str | None = None,
) -> None:
	from frappe.utils.xlsxutils import build_xlsx_response

	run, _settings, cols, data = view_rows(payroll_entry, parse(columns), parse(rows))
	keys = [c["key"] for c in cols]
	out = [[f"{run.pe.name}  {run.pe.company}  {run.pe.start_date} to {run.pe.end_date}"], []]
	out.append([c["label"] for c in cols])
	numeric = [c["key"] for c in cols if c["numeric"] and c["key"] not in numeric_skip]

	def total_row(label, rows):
		line = []
		for k in keys:
			if k == keys[0]:
				line.append(label)
			elif k in numeric:
				line.append(flt(sum(flt(r.v.get(k)) for r in rows if r.in_run), 2))
			else:
				line.append("")
		return line

	if group_by in ("branch", "department", "cost_center", "designation"):
		groups = {}
		for r in data:
			groups.setdefault(r.get(group_by) or _("Not set"), []).append(r)
		for name, rows_in in groups.items():
			out.append([name])
			out += [[cell(r, k) for k in keys] for r in rows_in]
			out.append(total_row(_("Subtotal {0}").format(name), rows_in))
	else:
		out += [[cell(r, k) for k in keys] for r in data]
	out.append(total_row(_("Total"), data))
	build_xlsx_response(out, frappe.scrub(f"payroll {run.pe.name}"))


@frappe.whitelist()
def bank_templates(payroll_entry: str) -> list:
	company = frappe.db.get_value("Payroll Entry", payroll_entry, "company")
	return frappe.get_list(
		"Payroll Bank File Template", filters={"company": company}, fields=["name", "bank", "file_type"]
	)


@frappe.whitelist(methods=["POST", "GET"])
def bank_file(payroll_entry: str, template: str) -> None:
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("read")
	t = frappe.get_doc("Payroll Bank File Template", template)
	t.check_permission("read")
	if t.company != pe.company:
		frappe.throw(_("{0} is for another company.").format(t.name))
	slips = frappe.get_list(
		"Salary Slip",
		filters={"payroll_entry": pe.name, "docstatus": 1},
		fields=["name", "employee"],
		limit_page_length=0,
	)
	if not slips:
		frappe.throw(_("Submit the salary slips first."))

	lines = []
	if t.include_header:
		lines.append([c.label for c in t.columns])
	for s in slips:
		emp = frappe.get_doc("Employee", s.employee)
		if emp.salary_mode != "Bank" or (t.bank and emp.bank_name != t.bank):
			continue
		slip = frappe.get_doc("Salary Slip", s.name)
		line = []
		for c in t.columns:
			if c.source == "Fixed Value":
				value = c.value
			elif c.source == "Employee Field":
				value = emp.get(c.fieldname)
			else:
				value = slip.get(c.fieldname)
			line.append(format_bank_value(value, t.date_format))
		lines.append(line)

	name = frappe.scrub(f"{t.name} {pe.name}")
	if t.file_type == "XLSX":
		from frappe.utils.xlsxutils import build_xlsx_response

		build_xlsx_response(lines, name)
		return
	buf = io.StringIO()
	csv.writer(buf, delimiter=t.delimiter or ",").writerows(lines)
	frappe.response["filename"] = f"{name}.csv"
	frappe.response["filecontent"] = buf.getvalue()
	frappe.response["type"] = "download"


def format_bank_value(value, date_format):
	if isinstance(value, datetime.date):
		return value.strftime(date_format or "%d/%m/%Y")
	if isinstance(value, float):
		return f"{value:.2f}"
	return "" if value is None else value


@frappe.whitelist()
def remittance_summary(payroll_entry: str) -> dict:
	run, settings, _cols, rows = view_rows(payroll_entry)
	end = getdate(run.pe.end_date)
	following = get_last_day(add_months(end, 1))
	out = []
	for m in settings.remittance_map:
		employee_share = sum(flt(r.v.get(f"c:{m['salary_component']}")) for r in rows if r.in_run)
		label = m.get("employer_contribution")
		employer_share = 0
		if label:
			employer_share = sum(flt(r.v.get(f"x:{label}")) for r in rows if r.in_run)
		day = min(cint(m.get("due_day")) or 9, following.day)
		out.append(
			{
				"payee": m["payee"],
				"component": m["salary_component"],
				"employee_share": flt(employee_share, 2),
				"employer_share": flt(employer_share, 2),
				"total": flt(employee_share + employer_share, 2),
				"due_date": str(following.replace(day=day)),
			}
		)
	return {
		"rows": out,
		"reports": statutory_reports(run.pe),
		"employer_cost_on": settings.enable_employer_cost,
	}


def statutory_reports(pe):
	if "csf_ke" not in frappe.get_installed_apps():
		return []
	out = []
	for keyword in ("P10", "NSSF", "SHIF", "Housing Levy"):
		for name in frappe.get_all(
			"Report", filters={"name": ["like", f"%{keyword}%"], "disabled": 0}, pluck="name"
		):
			out.append(
				{
					"name": name,
					"route": f"/app/query-report/{name}?company={pe.company}&from_date={pe.start_date}&to_date={pe.end_date}",
				}
			)
	return out


@frappe.whitelist(methods=["POST", "GET"])
def remittance_xlsx(payroll_entry: str) -> None:
	from frappe.utils.xlsxutils import build_xlsx_response

	data = remittance_summary(payroll_entry)["rows"]
	out = [[_("Payee"), _("Component"), _("Employee share"), _("Employer share"), _("Total"), _("Due date")]]
	out += [
		[r["payee"], r["component"], r["employee_share"], r["employer_share"], r["total"], r["due_date"]]
		for r in data
	]
	out.append(
		[
			_("Total"),
			"",
			sum(r["employee_share"] for r in data),
			sum(r["employer_share"] for r in data),
			sum(r["total"] for r in data),
			"",
		]
	)
	build_xlsx_response(out, frappe.scrub(f"remittance {payroll_entry}"))
