from unittest.mock import patch

import frappe
from frappe.utils import flt, getdate

from payroll_workbook.api.actions import apply_changes
from payroll_workbook.api.workbook import get_workbook, plan_changes, preview_rows
from payroll_workbook.tests import fixtures
from payroll_workbook.tests.utils import PayrollTestCase


def ssa_of(employee):
	return frappe.get_all(
		"Salary Structure Assignment",
		filters={"employee": employee, "docstatus": 1},
		fields=["name", "base", "from_date", "salary_structure", "amended_from"],
		order_by="from_date desc",
	)


def additional_of(employee, component, docstatus=1):
	return frappe.get_all(
		"Additional Salary",
		filters={"employee": employee, "salary_component": component, "docstatus": docstatus},
		fields=[
			"name",
			"amount",
			"is_recurring",
			"from_date",
			"to_date",
			"payroll_date",
			"disabled",
			"amended_from",
			"overwrite_salary_structure_amount",
			"pw_source",
		],
	)


class TestEditRules(PayrollTestCase):
	def apply(self, pe, *changes):
		res = apply_changes(pe.name, list(changes))
		self.assertTrue(res["ok"], res.get("errors"))
		return res

	def test_base_assignment_before_period_creates_new(self):
		pe = self.make_run()
		emp = self.e(10)
		old = self.emp[10]["ssa"]
		res = self.apply(pe, {"id": "1", "kind": "base", "employee": emp, "value": 61000})
		rows = ssa_of(emp)
		self.assertEqual(rows[0].base, 61000)
		self.assertEqual(getdate(rows[0].from_date), fixtures.start_date)
		self.assertEqual(rows[1].name, old)
		self.assertEqual(res["rows"][0].v["c:PW Basic Salary"], 61000)

	def test_base_assignment_on_period_start_is_amended(self):
		pe = self.make_run()
		emp = self.e(15)
		old = self.emp[15]["ssa"]
		self.apply(pe, {"id": "1", "kind": "base", "employee": emp, "value": 70000})
		rows = ssa_of(emp)
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].amended_from, old)
		self.assertEqual(rows[0].base, 70000)
		self.assertEqual(frappe.db.get_value("Salary Structure Assignment", old, "docstatus"), 2)

	def test_base_without_assignment_is_refused(self):
		pe = self.make_run()
		res = apply_changes(pe.name, [{"id": "1", "kind": "base", "employee": self.e(20), "value": 50000}])
		self.assertFalse(res["ok"])
		self.assertIn("Assign a structure first", res["errors"][0]["message"])

	def test_assign_structure_adds_employee_to_run(self):
		pe = self.make_run()
		emp = self.e(20)
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "structure",
				"employee": emp,
				"salary_structure": fixtures.structure,
				"base": 48000,
			},
		)
		rows = ssa_of(emp)
		self.assertEqual(rows[0].salary_structure, fixtures.structure)
		self.assertEqual(rows[0].base, 48000)
		self.assertIn(emp, [r.employee for r in frappe.get_doc("Payroll Entry", pe.name).employees])

	def test_structure_change_replaces_by_same_rules(self):
		pe = self.make_run()
		emp = self.e(11)
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "structure",
				"employee": emp,
				"salary_structure": fixtures.alt_structure,
				"base": 70000,
			},
		)
		rows = ssa_of(emp)
		self.assertEqual(rows[0].salary_structure, fixtures.alt_structure)
		self.assertEqual(getdate(rows[0].from_date), fixtures.start_date)
		self.assertEqual(len(rows), 2)

	def test_structure_from_date_after_period_start_is_refused(self):
		pe = self.make_run()
		res = apply_changes(
			pe.name,
			[
				{
					"id": "1",
					"kind": "structure",
					"employee": self.e(11),
					"salary_structure": fixtures.alt_structure,
					"base": 1,
					"from_date": "2026-12-10",
				}
			],
		)
		self.assertFalse(res["ok"])

	def test_additional_one_off_and_recurring(self):
		pe = self.make_run()
		emp = self.e(10)
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Commission",
				"value": 9000,
				"mode": "one_off",
			},
			{
				"id": "2",
				"kind": "additional",
				"employee": emp,
				"component": "PW Fuel Allowance",
				"value": 4000,
				"mode": "recurring",
				"from_date": "2026-12-01",
				"to_date": "2027-05-31",
			},
		)
		one = additional_of(emp, "PW Commission")
		self.assertEqual(one[0].amount, 9000)
		self.assertFalse(one[0].is_recurring)
		self.assertEqual(one[0].pw_source, "Workbook")
		rec = additional_of(emp, "PW Fuel Allowance")
		self.assertTrue(rec[0].is_recurring)
		self.assertEqual(getdate(rec[0].to_date), getdate("2027-05-31"))

	def test_one_off_change_amount_amends(self):
		pe = self.make_run()
		emp, old = self.e(1), self.emp[1]["commission"]
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Commission",
				"value": 17500,
				"mode": "change",
				"target": old,
			},
		)
		rows = additional_of(emp, "PW Commission")
		self.assertEqual(rows[0].amended_from, old)
		self.assertEqual(rows[0].amount, 17500)

	def test_one_off_remove_cancels(self):
		pe = self.make_run()
		emp, old = self.e(2), self.emp[2]["commission"]
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Commission",
				"value": 0,
				"mode": "remove",
				"target": old,
			},
		)
		self.assertEqual(frappe.db.get_value("Additional Salary", old, "docstatus"), 2)

	def test_value_cleared_cancels(self):
		pe = self.make_run()
		emp, old = self.e(2), self.emp[2]["commission"]
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Commission",
				"value": 0,
				"mode": "change",
				"target": old,
			},
		)
		self.assertEqual(frappe.db.get_value("Additional Salary", old, "docstatus"), 2)

	def test_one_off_add_another(self):
		pe = self.make_run()
		emp = self.e(1)
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Commission",
				"value": 1000,
				"mode": "add_another",
				"target": self.emp[1]["commission"],
			},
		)
		self.assertEqual(len(additional_of(emp, "PW Commission")), 2)

	def test_recurring_change_from_this_month_on(self):
		pe = self.make_run()
		emp, old = self.e(3), self.emp[3]["fuel"]
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Fuel Allowance",
				"value": 6000,
				"mode": "from_now",
				"target": old,
			},
		)
		self.assertEqual(frappe.db.get_value("Additional Salary", old, "disabled"), 1)
		live = [r for r in additional_of(emp, "PW Fuel Allowance") if not r.disabled]
		self.assertEqual(len(live), 1)
		self.assertEqual(live[0].amount, 6000)
		self.assertEqual(getdate(live[0].from_date), fixtures.start_date)
		self.assertEqual(getdate(live[0].to_date), getdate("2027-03-31"))

	def test_recurring_this_month_only(self):
		pe = self.make_run()
		emp, old = self.e(3), self.emp[3]["fuel"]
		res = self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Fuel Allowance",
				"value": 9000,
				"mode": "this_month",
				"target": old,
			},
		)
		live = [r for r in additional_of(emp, "PW Fuel Allowance") if not r.disabled]
		one_off = [r for r in live if not r.is_recurring]
		recurring = [r for r in live if r.is_recurring]
		self.assertEqual(one_off[0].amount, 9000)
		self.assertEqual(recurring[0].amount, 5000)
		self.assertEqual(getdate(recurring[0].from_date), getdate("2027-01-01"))
		self.assertEqual(res["rows"][0].v["c:PW Fuel Allowance"], 9000)

	def test_recurring_starting_this_period_is_cancelled_when_removed(self):
		pe = self.make_run()
		emp, old = self.e(4), self.emp[4]["fuel"]
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": emp,
				"component": "PW Fuel Allowance",
				"value": 0,
				"mode": "remove",
				"target": old,
			},
		)
		self.assertEqual(frappe.db.get_value("Additional Salary", old, "docstatus"), 2)

	def test_several_documents_feed_one_cell(self):
		pe = self.make_run()
		wb = get_workbook(pe.name)
		row = next(r for r in wb["rows"] if r.employee == self.e(7))
		self.assertEqual(row.v["c:PW Commission"], 10000)
		self.assertEqual(
			sorted(row.additional["PW Commission"]),
			sorted([self.emp[7]["commission_a"], self.emp[7]["commission_b"]]),
		)
		self.apply(
			pe,
			{
				"id": "1",
				"kind": "additional",
				"employee": self.e(7),
				"component": "PW Commission",
				"value": 1000,
				"mode": "change",
				"target": self.emp[7]["commission_a"],
			},
		)
		total = sum(r.amount for r in additional_of(self.e(7), "PW Commission"))
		self.assertEqual(total, 7000)

	def test_linked_source_is_refused(self):
		pe = self.make_run()
		res = apply_changes(
			pe.name,
			[
				{
					"id": "1",
					"kind": "additional",
					"employee": self.e(8),
					"component": "PW Advance Recovery",
					"value": 0,
					"mode": "remove",
					"target": self.emp[8]["advance"],
				}
			],
		)
		self.assertFalse(res["ok"])

	def test_calculated_cells_are_read_only(self):
		pe = self.make_run()
		row = next(r for r in get_workbook(pe.name)["rows"] if r.employee == self.e(9))
		for comp in ("PW Basic Salary", "PW NSSF", "PW SHIF", "PW AHL", "PW PAYE"):
			self.assertEqual(row.ro[f"c:{comp}"], "calculated", comp)
		self.assertEqual(row.ro["c:PW Taxable Pay"], "statistical")
		self.assertNotIn("gross_pay", row.ed)

	def test_preview_rows_saves_nothing(self):
		pe = self.make_run()
		emp = self.e(10)
		before = frappe.db.count("Salary Structure Assignment")
		res = preview_rows(
			pe.name,
			[emp],
			[
				{"id": "1", "kind": "base", "employee": emp, "value": 100000},
				{
					"id": "2",
					"kind": "additional",
					"employee": emp,
					"component": "PW Commission",
					"value": 5000,
					"mode": "one_off",
				},
			],
		)
		row = res["rows"][0]
		self.assertEqual(row.v["c:PW Basic Salary"], 100000)
		self.assertEqual(row.v["c:PW Commission"], 5000)
		self.assertEqual(row.v["c:PW NSSF"], 6480)
		self.assertEqual(before, frappe.db.count("Salary Structure Assignment"))

	def test_preview_matches_applied_result(self):
		pe = self.make_run()
		emp = self.e(12)
		changes = [
			{"id": "1", "kind": "base", "employee": emp, "value": 99000},
			{
				"id": "2",
				"kind": "additional",
				"employee": emp,
				"component": "PW Recoveries",
				"value": 1500,
				"mode": "one_off",
			},
		]
		staged = preview_rows(pe.name, [emp], changes)["rows"][0]
		applied = self.apply(pe, *changes)["rows"][0]
		self.assertAlmostEqual(staged.v["net_pay"], applied.v["net_pay"], places=2)

	def test_review_plan_lists_actions_and_net(self):
		pe = self.make_run()
		res = plan_changes(
			pe.name,
			[
				{"id": "1", "kind": "base", "employee": self.e(10), "value": 61000},
				{
					"id": "2",
					"kind": "additional",
					"employee": self.e(2),
					"component": "PW Commission",
					"value": 0,
					"mode": "remove",
					"target": self.emp[2]["commission"],
				},
			],
		)
		verbs = {(s["verb"], s["doctype"]): s["count"] for s in res["summary"]}
		self.assertEqual(verbs[("Create", "Salary Structure Assignment")], 1)
		self.assertEqual(verbs[("Cancel", "Additional Salary")], 1)
		net = {n["employee"]: n for n in res["net"]}
		self.assertGreater(net[self.e(10)]["new"], net[self.e(10)]["old"])
		self.assertLess(net[self.e(2)]["new"], net[self.e(2)]["old"])

	def test_apply_is_atomic(self):
		pe = self.make_run()
		emp = self.e(10)
		before = len(ssa_of(emp))
		with patch("payroll_workbook.api.actions.do_as_cancel", side_effect=frappe.ValidationError("boom")):
			res = apply_changes(
				pe.name,
				[
					{"id": "1", "kind": "base", "employee": emp, "value": 61000},
					{
						"id": "2",
						"kind": "additional",
						"employee": self.e(2),
						"component": "PW Commission",
						"value": 0,
						"mode": "remove",
						"target": self.emp[2]["commission"],
					},
				],
			)
		self.assertFalse(res["ok"])
		self.assertEqual(len(ssa_of(emp)), before)
		self.assertEqual(frappe.db.get_value("Additional Salary", self.emp[2]["commission"], "docstatus"), 1)

	def test_draft_slips_are_rebuilt(self):
		pe = self.make_run()
		pe.submit()
		emp = self.e(10)
		res = self.apply(pe, {"id": "1", "kind": "base", "employee": emp, "value": 61000})
		slips = frappe.get_all(
			"Salary Slip",
			filters={"employee": emp, "payroll_entry": pe.name},
			fields=["name", "gross_pay", "docstatus"],
		)
		self.assertEqual(len(slips), 1)
		self.assertEqual(slips[0].docstatus, 0)
		self.assertEqual(flt(slips[0].gross_pay), 71000)
		self.assertEqual(res["rows"][0].source, "slip")
		self.assertFalse(res["rows"][0].get("out_of_date"))

	def test_conflict_refuses_and_reloads(self):
		pe = self.make_run()
		emp = self.e(1)
		target = self.emp[1]["commission"]
		stale = {f"Additional Salary:{target}": "2000-01-01 00:00:00.000000"}
		res = apply_changes(
			pe.name,
			[
				{
					"id": "1",
					"kind": "additional",
					"employee": emp,
					"component": "PW Commission",
					"value": 1,
					"mode": "change",
					"target": target,
					"mods": stale,
				}
			],
		)
		self.assertFalse(res["ok"])
		self.assertEqual(res["conflicts"], [emp])
		self.assertEqual(frappe.db.get_value("Additional Salary", target, "docstatus"), 1)

	def test_change_log_records_actions(self):
		pe = self.make_run()
		res = self.apply(
			pe, {"id": "1", "kind": "base", "employee": self.e(10), "value": 61000, "note": "raise"}
		)
		log = frappe.get_all(
			"Payroll Workbook Change Log",
			filters={"batch": res["batch"]},
			fields=["action", "old_value", "new_value", "note", "document_type"],
		)
		self.assertEqual(log[0].action, "Created")
		self.assertEqual(log[0].new_value, "61000.0")
		self.assertEqual(log[0].note, "raise")
