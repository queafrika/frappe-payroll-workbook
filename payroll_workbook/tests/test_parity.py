import frappe
from frappe.utils import flt

from payroll_workbook.api.workbook import get_workbook
from payroll_workbook.engine.preview import preview_employee
from payroll_workbook.tests import fixtures
from payroll_workbook.tests.utils import PayrollTestCase


class TestParity(PayrollTestCase):
	def test_preview_equals_created_slips(self):
		pe = self.make_run()
		employees = [r.employee for r in pe.employees]
		self.assertEqual(len(employees), 19)
		previews = {e: preview_employee(pe, e) for e in employees}
		for e, p in previews.items():
			self.assertIsNone(p.error, f"{e}: {p.error}")

		pe.submit()
		slips = frappe.get_all("Salary Slip", filters={"payroll_entry": pe.name}, pluck="name")
		self.assertEqual(len(slips), len(employees))
		for name in slips:
			slip = frappe.get_doc("Salary Slip", name)
			p = previews[slip.employee]
			for f in ("gross_pay", "total_deduction", "net_pay", "payment_days", "total_working_days"):
				self.assertAlmostEqual(flt(slip.get(f)), flt(p.get(f)), places=2, msg=f"{slip.employee} {f}")
			amounts = {}
			for row in slip.earnings + slip.deductions:
				amounts[row.salary_component] = flt(amounts.get(row.salary_component)) + flt(row.amount)
			self.assertEqual(
				set(amounts),
				{k for k, c in p.components.items() if c.table != "employer_contributions"},
				slip.employee,
			)
			for comp, amount in amounts.items():
				self.assertAlmostEqual(
					amount, p.components[comp].amount, places=2, msg=f"{slip.employee} {comp}"
				)

	def test_partial_days_and_inputs_show_up(self):
		pe = self.make_run()
		joiner = preview_employee(pe, self.e(13))
		self.assertLess(joiner.payment_days, joiner.total_working_days)
		self.assertIn("PW Commission", joiner.components)
		leaver = preview_employee(pe, self.e(14))
		self.assertLess(leaver.payment_days, leaver.total_working_days)
		self.assertNotIn("PW Fuel Allowance", leaver.components)
		fuel = preview_employee(pe, self.e(3))
		self.assertEqual(fuel.components["PW Fuel Allowance"].amount, 5000)
		overwrite = preview_employee(pe, self.e(5))
		self.assertEqual(overwrite.components["PW House Allowance"].amount, 25000)
		two = preview_employee(pe, self.e(7))
		self.assertEqual(two.components["PW Commission"].amount, 10000)
		self.assertEqual(len(two.components["PW Commission"].additional_salary), 2)

	def test_trace_explains_formulas(self):
		pe = self.make_run()
		p = preview_employee(pe, self.e(9))
		nssf = p.traces["PW NSSF"]
		self.assertEqual(nssf["k"], "formula")
		self.assertEqual(nssf["r"], 6480)
		self.assertIn(["gross_pay", flt(p.gross_pay, 4)], nssf["v"])
		tp = p.traces["PW Taxable Pay"]
		self.assertEqual(tp["k"], "statistical")
		ab = fixtures.actual_abbrs()
		self.assertEqual([v[0] for v in tp["v"]], ["gross_pay", ab["NSSF"], ab["SHIF"], ab["AHL"]])
		gp = p.traces["PW Gross Pay"]
		self.assertEqual(
			gp["r"], p.components["PW Basic Salary"].amount + p.components["PW House Allowance"].amount
		)
		self.assertEqual(p.traces["base"]["a"], [self.emp[9]["ssa"]])
		self.assertEqual(p.traces["PW House Allowance"]["k"], "fixed")

	def test_workbook_matches_slips_after_creation(self):
		pe = self.make_run()
		before = get_workbook(pe.name)
		pe.submit()
		after = get_workbook(pe.name)
		self.assertEqual(after["header"]["stage"], "slips_created")
		b = {r.employee: r for r in before["rows"]}
		for r in after["rows"]:
			if not r.in_run:
				continue
			self.assertEqual(r.source, "slip")
			self.assertFalse(r.get("out_of_date"), r.employee)
			self.assertAlmostEqual(r.v["net_pay"], b[r.employee].v["net_pay"], places=2)

	def test_unassigned_employee_shows_none(self):
		pe = self.make_run()
		wb = get_workbook(pe.name)
		row = next(r for r in wb["rows"] if r.employee == self.e(20))
		self.assertFalse(row.in_run)
		self.assertIsNone(row.salary_structure)
		self.assertEqual(row.ed.get("salary_structure"), "structure")
		codes = {(x["code"], x["employee"]) for x in wb["exceptions"]}
		self.assertIn(("no_structure", self.e(20)), codes)

	def test_columns_union_and_blanks(self):
		pe = self.make_run()
		wb = get_workbook(pe.name)
		keys = [c["key"] for c in wb["columns"]]
		self.assertEqual(keys[:3], ["employee", "employee_name", "salary_structure"])
		self.assertEqual(keys[-1], "net_pay")
		self.assertLess(keys.index("c:PW Basic Salary"), keys.index("c:PW Commission"))
		self.assertLess(keys.index("c:PW PAYE"), keys.index("c:PW Recoveries"))
		row = next(r for r in wb["rows"] if r.employee == self.e(10))
		self.assertNotIn("c:PW Commission", row.v)
		self.assertEqual(row.ro["c:PW Basic Salary"], "calculated")
		self.assertEqual(row.ed["c:PW Commission"], "additional")
		self.assertEqual(row.ed["base"], "base")
		linked = next(r for r in wb["rows"] if r.employee == self.e(8))
		self.assertEqual(linked.ro["c:PW Advance Recovery"], "linked")

	def test_build_cache_restores_patches(self):
		from hrms.payroll.doctype.salary_slip import salary_slip as slip_module

		from payroll_workbook.engine.cache import build_cache

		pe = self.make_run()
		before = (slip_module.get_additional_salaries, slip_module.get_holiday_list_ranges_for_employee)
		with self.assertRaises(ValueError):
			with build_cache(pe, [r.employee for r in pe.employees]):
				self.assertIsNot(slip_module.get_additional_salaries, before[0])
				raise ValueError
		self.assertEqual(
			(slip_module.get_additional_salaries, slip_module.get_holiday_list_ranges_for_employee), before
		)
		self.assertNotIn("get_value", frappe.db.__dict__)
