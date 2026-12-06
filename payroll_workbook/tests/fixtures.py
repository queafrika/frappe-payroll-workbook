"""A Kenya-style payroll company for tests. Everything is created in the open transaction."""

import frappe
from frappe.utils import add_days, getdate

company = "PW Test Kenya Ltd"
abbr = "PWK"
start_date = getdate("2026-12-01")
end_date = getdate("2026-12-31")
structure = "PW Kenya Monthly"
alt_structure = "PW Kenya Flat"

paye = (
	"max(0, (min({TP}, 24000) * 0.10 + max(0, min({TP}, 32333) - 24000) * 0.25"
	" + max(0, min({TP}, 500000) - 32333) * 0.30 + max(0, min({TP}, 800000) - 500000) * 0.325"
	" + max(0, {TP} - 800000) * 0.35) - 2400)"
)

components = [
	# name, abbr, type, statistical, depends on payment days, tax
	("PW Basic Salary", "B", "Earning", 0, 1),
	("PW House Allowance", "HA", "Earning", 0, 1),
	("PW Commission", "COM", "Earning", 0, 0),
	("PW Fuel Allowance", "FUEL", "Earning", 0, 0),
	("PW Gross Pay", "GP", "Earning", 1, 0),
	("PW NSSF", "NSSF", "Deduction", 0, 0),
	("PW SHIF", "SHIF", "Deduction", 0, 0),
	("PW AHL", "AHL", "Deduction", 0, 0),
	("PW Taxable Pay", "TP", "Deduction", 1, 0),
	("PW PAYE", "PAYE", "Deduction", 0, 0),
	("PW Recoveries", "REC", "Deduction", 0, 0),
	("PW Advance Recovery", "ADV", "Deduction", 0, 0),
]


def setup():
	make_company()
	make_holiday_list()
	for name, ab, type_, stat, pd in components:
		make_component(name, ab, type_, stat, pd)
	make_structure(
		structure,
		[
			("earnings", "PW Basic Salary", "base", None),
			("earnings", "PW House Allowance", None, 10000),
			("earnings", "PW Gross Pay", "{B} + {HA}", None),
			("deductions", "PW NSSF", "min(gross_pay * 0.06, 6480)", None),
			("deductions", "PW SHIF", "max(gross_pay * 0.0275, 300)", None),
			("deductions", "PW AHL", "gross_pay * 0.015", None),
			("deductions", "PW Taxable Pay", "gross_pay - {NSSF} - {SHIF} - {AHL}", None),
			("deductions", "PW PAYE", paye, None),
		],
	)
	make_structure(
		alt_structure,
		[
			("earnings", "PW Basic Salary", "base", None),
			("deductions", "PW NSSF", "min(gross_pay * 0.06, 6480)", None),
		],
	)
	return employees()


def make_company():
	if frappe.db.exists("Company", company):
		return
	frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": company,
			"abbr": abbr,
			"default_currency": "KES",
			"country": "Kenya",
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": "Standard",
		}
	).insert()
	payable = frappe.db.get_value("Account", {"company": company, "account_name": "Payroll Payable"})
	if not payable:
		parent = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Payable", "is_group": 1}
		) or frappe.db.get_value("Account", {"company": company, "root_type": "Liability", "is_group": 1})
		payable = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": "Payroll Payable",
					"company": company,
					"parent_account": parent,
					"account_type": "Payable",
					"root_type": "Liability",
				}
			)
			.insert()
			.name
		)
	frappe.db.set_value("Account", payable, "account_type", "Payable")
	frappe.db.set_value("Company", company, "default_payroll_payable_account", payable)
	frappe.flags.pw_expense_account = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 0}
	)


def make_holiday_list():
	name = "PW Test Holidays 2026"
	if not frappe.db.exists("Holiday List", name):
		frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": name,
				"from_date": "2026-01-01",
				"to_date": "2026-12-31",
				"holidays": [
					{"holiday_date": "2026-12-25", "description": "Christmas"},
					{"holiday_date": "2026-12-26", "description": "Boxing Day"},
				],
			}
		).insert()
	frappe.db.set_value("Company", company, "default_holiday_list", name)
	if frappe.db.exists("DocType", "Holiday List Assignment") and not frappe.db.exists(
		"Holiday List Assignment", {"assigned_to": company, "docstatus": 1}
	):
		frappe.get_doc(
			{
				"doctype": "Holiday List Assignment",
				"applicable_for": "Company",
				"assigned_to": company,
				"holiday_list": name,
				"from_date": "2026-01-01",
			}
		).submit()


def make_component(name, ab, type_, statistical, depends):
	if frappe.db.exists("Salary Component", name):
		return
	doc = frappe.get_doc(
		{
			"doctype": "Salary Component",
			"salary_component": name,
			"salary_component_abbr": ab,
			"type": type_,
			"statistical_component": statistical,
			"depends_on_payment_days": depends,
			"remove_if_zero_valued": 1 if not statistical else 0,
		}
	)
	if not statistical and frappe.flags.pw_expense_account:
		doc.append("accounts", {"company": company, "account": frappe.flags.pw_expense_account})
	doc.insert()


def actual_abbrs():
	"""Abbreviations HRMS gave the fixture components; a site may already use B or NSSF."""
	return {
		ab: frappe.db.get_value("Salary Component", name, "salary_component_abbr")
		for name, ab, *_r in components
	}


def make_structure(name, rows):
	if frappe.db.exists("Salary Structure", name):
		return
	abbrs = actual_abbrs()
	doc = frappe.get_doc(
		{
			"doctype": "Salary Structure",
			"name": name,
			"__newname": name,
			"company": company,
			"payroll_frequency": "Monthly",
			"currency": "KES",
			"is_active": "Yes",
		}
	)
	for table, comp, formula, amount in rows:
		ab = frappe.db.get_value("Salary Component", comp, "salary_component_abbr")
		doc.append(
			table,
			{
				"salary_component": comp,
				"abbr": ab,
				"amount_based_on_formula": 1 if formula else 0,
				"formula": formula.format(**abbrs) if formula else None,
				"amount": amount or 0,
				"statistical_component": frappe.db.get_value(
					"Salary Component", comp, "statistical_component"
				),
				"depends_on_payment_days": frappe.db.get_value(
					"Salary Component", comp, "depends_on_payment_days"
				),
			},
		)
	doc.insert()
	doc.submit()


def make_employee(i, **kw):
	email = f"pw.emp{i}@example.com"
	name = frappe.db.get_value("Employee", {"company_email": email})
	if name:
		return name
	doc = frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": f"PW Staff {i:02d}",
			"company": company,
			"gender": "Female" if i % 2 else "Male",
			"date_of_birth": "1990-05-0" + str(1 + i % 9),
			"date_of_joining": kw.pop("date_of_joining", "2025-01-01"),
			"status": "Active",
			"company_email": email,
			"prefered_contact_email": "Company Email",
			"salary_mode": "Bank",
			"bank_name": None,
			"bank_ac_no": f"0100{i:06d}",
			"holiday_list": "PW Test Holidays 2026",
			"leave_approver": "Administrator",
		}
	)
	doc.update(kw)
	fill_mandatory(doc, i)
	doc.insert()
	return doc.name


def fill_mandatory(doc, i):
	"""Sites add their own required Employee fields; give each a plausible value."""
	for df in doc.meta.fields:
		if not df.reqd or doc.get(df.fieldname) not in (None, ""):
			continue
		if df.fieldtype in ("Data", "Small Text", "Text"):
			doc.set(df.fieldname, f"{df.fieldname[:3].upper()}{i:06d}")
		elif df.fieldtype in ("Int", "Float", "Currency"):
			doc.set(df.fieldname, i)
		elif df.fieldtype == "Date":
			doc.set(df.fieldname, "1990-01-01")
		elif df.fieldtype == "Select" and df.options:
			doc.set(df.fieldname, next(o for o in df.options.split("\n") if o))
		elif df.fieldtype == "Link":
			doc.set(df.fieldname, frappe.db.get_value(df.options, {}, "name"))


def assign(employee, base, from_date="2026-01-01", salary_structure=structure):
	doc = frappe.get_doc(
		{
			"doctype": "Salary Structure Assignment",
			"employee": employee,
			"salary_structure": salary_structure,
			"company": company,
			"currency": "KES",
			"from_date": from_date,
			"base": base,
			"payroll_payable_account": frappe.db.get_value(
				"Company", company, "default_payroll_payable_account"
			),
		}
	)
	doc.insert()
	doc.submit()
	return doc.name


def additional(
	employee,
	component,
	amount,
	recurring=False,
	from_date=None,
	to_date=None,
	payroll_date=None,
	overwrite=0,
	**kw,
):
	doc = frappe.get_doc(
		{
			"doctype": "Additional Salary",
			"employee": employee,
			"company": company,
			"currency": "KES",
			"salary_component": component,
			"amount": amount,
			"is_recurring": 1 if recurring else 0,
			"from_date": from_date,
			"to_date": to_date,
			"payroll_date": payroll_date or "2026-12-31",
			"overwrite_salary_structure_amount": overwrite,
		}
	)
	doc.update(kw)
	doc.insert()
	doc.submit()
	return doc.name


def employees():
	"""20 employees: plain, joiners, leavers, one-off and recurring inputs, an overwrite, one unassigned."""
	out = {}
	bases = [
		30000,
		45000,
		60000,
		85000,
		120000,
		150000,
		200000,
		250000,
		300000,
		52000,
		70000,
		95000,
		110000,
		40000,
		65000,
		175000,
		22000,
		130000,
		80000,
	]
	for i, base in enumerate(bases, start=1):
		kw = {}
		if i == 13:
			kw["date_of_joining"] = "2026-12-15"
		if i == 14:
			kw["relieving_date"] = "2026-12-20"
		emp = make_employee(i, **kw)
		from_date = "2026-12-15" if i == 13 else ("2026-12-01" if i == 15 else "2026-01-01")
		out[i] = {"employee": emp, "ssa": assign(emp, base, from_date)}
	out[20] = {"employee": make_employee(20), "ssa": None}

	e = lambda i: out[i]["employee"]  # noqa: E731
	out[1]["commission"] = additional(e(1), "PW Commission", 15000)
	out[2]["commission"] = additional(e(2), "PW Commission", 8000)
	out[3]["fuel"] = additional(
		e(3), "PW Fuel Allowance", 5000, recurring=True, from_date="2026-10-01", to_date="2027-03-31"
	)
	out[4]["fuel"] = additional(
		e(4), "PW Fuel Allowance", 7500, recurring=True, from_date="2026-12-01", to_date="2027-06-30"
	)
	out[5]["house"] = additional(e(5), "PW House Allowance", 25000, overwrite=1)
	out[6]["recovery"] = additional(e(6), "PW Recoveries", 3000)
	out[7]["commission_a"] = additional(e(7), "PW Commission", 4000)
	out[7]["commission_b"] = additional(e(7), "PW Commission", 6000)
	out[8]["advance"] = additional(
		e(8), "PW Advance Recovery", 2000, ref_doctype="Employee", ref_docname=e(8)
	)
	out[13]["commission"] = additional(e(13), "PW Commission", 3000)
	out[14]["fuel"] = additional(
		e(14), "PW Fuel Allowance", 2000, recurring=True, from_date="2026-06-01", to_date="2026-12-20"
	)
	return out


def payroll_entry(**kw):
	payable = frappe.db.get_value("Company", company, "default_payroll_payable_account")
	bank = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0})
	cost_center = frappe.get_cached_value("Company", company, "cost_center")
	pe = frappe.get_doc(
		{
			"doctype": "Payroll Entry",
			"company": company,
			"posting_date": end_date,
			"payroll_frequency": "Monthly",
			"start_date": start_date,
			"end_date": end_date,
			"currency": "KES",
			"exchange_rate": 1,
			"payroll_payable_account": payable,
			"payment_account": bank,
			"cost_center": cost_center,
		}
	)
	pe.update(kw)
	pe.insert()
	pe.fill_employee_details()
	pe.save()
	return pe


def next_day(d):
	return add_days(d, 1)
