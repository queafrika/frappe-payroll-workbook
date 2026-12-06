"""Demo data for browser checks; teardown removes every record setup makes.

bench --site <site> execute payroll_workbook.tests.demo.setup
bench --site <site> execute payroll_workbook.tests.demo.teardown
"""

import frappe

from payroll_workbook.tests import fixtures


def setup():
	current = frappe.db.get_single_value("Payroll Settings", "email_salary_slip_to_employee")
	if frappe.db.get_default("pw_demo_email_setting") is None:
		frappe.db.set_default("pw_demo_email_setting", str(current or 0))
	frappe.db.set_single_value("Payroll Settings", "email_salary_slip_to_employee", 0)
	fixtures.setup()
	pe = fixtures.payroll_entry()
	frappe.db.commit()
	print(pe.name)
	return pe.name


def teardown():
	company = fixtures.company
	frappe.flags.in_test = True
	for pe in frappe.get_all("Payroll Entry", {"company": company}, pluck="name"):
		doc = frappe.get_doc("Payroll Entry", pe)
		if doc.docstatus == 1:
			doc.cancel()
	for name in frappe.get_all("Salary Slip", {"company": company}, pluck="name"):
		cancel_delete("Salary Slip", name)
	for pe in frappe.get_all("Payroll Entry", {"company": company}, pluck="name"):
		frappe.db.delete("Payroll Workbook Note", {"payroll_entry": pe})
		frappe.db.delete("Payroll Workbook Change Log", {"payroll_entry": pe})
		cancel_delete("Payroll Entry", pe)
	for doctype in ("Additional Salary", "Salary Structure Assignment"):
		for name in frappe.get_all(doctype, {"company": company}, pluck="name"):
			cancel_delete(doctype, name)
	for name in frappe.get_all("Employee", {"company": company}, pluck="name"):
		frappe.delete_doc("Employee", name, force=True, ignore_permissions=True)
	for name in (fixtures.structure, fixtures.alt_structure):
		if frappe.db.exists("Salary Structure", name):
			cancel_delete("Salary Structure", name)
	for name, *_rest in fixtures.components:
		if frappe.db.exists("Salary Component", name):
			frappe.delete_doc("Salary Component", name, force=True, ignore_permissions=True)
	if frappe.db.exists("DocType", "Holiday List Assignment"):
		for name in frappe.get_all("Holiday List Assignment", {"assigned_to": company}, pluck="name"):
			cancel_delete("Holiday List Assignment", name)
	if frappe.db.exists("Payroll Workbook Settings", company):
		frappe.delete_doc("Payroll Workbook Settings", company, force=True, ignore_permissions=True)
	for name in frappe.get_all("Journal Entry", {"company": company}, pluck="name"):
		cancel_delete("Journal Entry", name)
	# ledger rows block erpnext from removing the company's accounts
	for doctype in ("GL Entry", "Payment Ledger Entry"):
		frappe.db.delete(doctype, {"company": company})
	if frappe.db.exists("Company", company):
		frappe.db.set_value("Company", company, "default_holiday_list", None)
		frappe.delete_doc("Company", company, force=True, ignore_permissions=True)
	for doctype in (
		"Account",
		"Cost Center",
		"Expense Claim Account",
		"Mode of Payment Account",
		"Party Account",
	):
		frappe.db.delete(doctype, {"company": company})
	if frappe.db.exists("Holiday List", "PW Test Holidays 2026"):
		frappe.delete_doc("Holiday List", "PW Test Holidays 2026", force=True, ignore_permissions=True)
	deleted = frappe.qb.DocType("Deleted Document")
	frappe.qb.from_(deleted).delete().where(
		deleted.data.like(f"%{company}%")
		| deleted.data.like("%PW Test Holidays 2026%")
		| deleted.deleted_name.like("PW %")
	).run()
	saved = frappe.db.get_default("pw_demo_email_setting")
	if saved is not None:
		frappe.db.set_single_value("Payroll Settings", "email_salary_slip_to_employee", int(saved))
		frappe.db.set_default("pw_demo_email_setting", None)
	frappe.db.commit()
	print("demo data removed")


def cancel_delete(doctype, name):
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus == 1:
		doc.flags.ignore_links = True
		doc.cancel()
	frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)


def perf(extra=80):
	"""Tops the demo up to 100 employees and times a full build and a one-row preview."""
	import time

	from payroll_workbook.api.workbook import get_workbook, preview_rows

	frappe.flags.in_test = True
	for i in range(21, 21 + int(extra)):
		emp = fixtures.make_employee(i)
		if not frappe.db.exists("Salary Structure Assignment", {"employee": emp, "docstatus": 1}):
			fixtures.assign(emp, 30000 + i * 1000)
	pe = frappe.get_all("Payroll Entry", {"company": fixtures.company, "docstatus": 0}, pluck="name", limit=1)
	pe = frappe.get_doc("Payroll Entry", pe[0]) if pe else fixtures.payroll_entry()
	pe.fill_employee_details()
	pe.save()
	frappe.db.commit()
	frappe.flags.in_test = False
	timings = []
	for _i in range(3):
		t = time.perf_counter()
		wb = get_workbook(pe.name, background=0)
		timings.append(time.perf_counter() - t)
	emp = wb["rows"][0]["employee"]
	change = [{"id": "1", "kind": "base", "employee": emp, "value": 45678}]
	rows = []
	for _i in range(5):
		t = time.perf_counter()
		preview_rows(pe.name, [emp], change)
		rows.append(time.perf_counter() - t)
	print(
		f"{pe.name}: {len(wb['rows'])} rows, build {[round(x, 2) for x in timings]} s, "
		f"one row {[round(x * 1000) for x in rows]} ms"
	)


def profile():
	import cProfile
	import io
	import pstats

	from payroll_workbook.api.workbook import get_workbook

	pe = frappe.get_all(
		"Payroll Entry", {"company": fixtures.company, "docstatus": 0}, pluck="name", limit=1
	)[0]
	get_workbook(pe, background=0)
	prof = cProfile.Profile()
	prof.enable()
	get_workbook(pe, background=0)
	prof.disable()
	out = io.StringIO()
	st = pstats.Stats(prof, stream=out)
	st.sort_stats("cumulative").print_stats(70)
	print(out.getvalue())
