import frappe

from payroll_workbook.api import lifecycle, lock
from payroll_workbook.api.actions import apply_changes
from payroll_workbook.api.workbook import get_workbook, preview_rows
from payroll_workbook.tests.utils import PayrollTestCase


class TestLifecycle(PayrollTestCase):
	def ready_run(self):
		"""A run whose blocking exceptions are cleared: the unassigned employee is excluded."""
		pe = self.make_run()
		from payroll_workbook.api.notes import acknowledge

		acknowledge(pe.name, f"no_structure:{self.e(20)}:salary_structure", "not paid here", "Exclusion")
		return pe

	def test_stages_and_lock(self):
		pe = self.ready_run()
		self.assertEqual(get_workbook(pe.name)["header"]["stage"], "draft")
		lifecycle.create_slips(pe.name)
		self.assertEqual(lifecycle.progress(pe.name)["stage"], "slips_created")
		lifecycle.submit_slips(pe.name)
		wb = get_workbook(pe.name)
		self.assertEqual(wb["header"]["stage"], "slips_submitted")
		self.assertTrue(wb["header"]["locked"])
		self.assertTrue(wb["permissions"]["can_edit"])
		row = next(r for r in wb["rows"] if r.employee == self.e(10))
		self.assertTrue(row.locked)
		self.assertEqual(row.ed, {})

		change = {"id": "1", "kind": "base", "employee": self.e(10), "value": 1}
		res = apply_changes(pe.name, [change])
		self.assertFalse(res["ok"])
		self.assertIn("locked", res["errors"][0]["message"])
		self.assertTrue(preview_rows(pe.name, [self.e(10)], [change])["errors"])
		self.assertRaises(frappe.ValidationError, lifecycle.create_slips, pe.name)

	def test_submit_blocked_by_exception(self):
		pe = self.ready_run()
		lifecycle.create_slips(pe.name)
		frappe.db.set_value("Employee", self.e(14), "status", "Left")
		self.assertRaises(frappe.ValidationError, lifecycle.submit_slips, pe.name)
		self.assertEqual(lifecycle.progress(pe.name)["stage"], "slips_created")

	def test_cancel_and_amend_opens_new_draft(self):
		pe = self.ready_run()
		lifecycle.create_slips(pe.name)
		lifecycle.submit_slips(pe.name)
		preview = lifecycle.cancel_preview(pe.name)
		self.assertEqual(preview["submitted_slips"], 19)
		lifecycle.cancel_run(pe.name)
		self.assertEqual(get_workbook(pe.name)["header"]["stage"], "cancelled")
		self.assertFalse(frappe.get_all("Salary Slip", filters={"payroll_entry": pe.name, "docstatus": 1}))
		new = lifecycle.amend_run(pe.name)
		doc = frappe.get_doc("Payroll Entry", new)
		self.assertEqual(doc.amended_from, pe.name)
		self.assertEqual(doc.docstatus, 0)
		self.assertEqual(len(doc.employees), 19)
		self.assertEqual(get_workbook(new)["header"]["stage"], "draft")

	def test_soft_lock_second_user_is_read_only(self):
		pe = self.make_run()
		lock.take(pe.name)
		frappe.cache.set_value(
			lock.key(pe.name),
			{"user": "someone@example.com", "at": __import__("time").time()},
			expires_in_sec=60,
		)
		self.assertRaises(frappe.ValidationError, lock.require, pe.name)
		res = lock.heartbeat(pe.name)
		self.assertFalse(res["mine"])
		res = lock.heartbeat(pe.name, force=1)
		self.assertTrue(res["mine"])
		frappe.cache.delete_value(lock.key(pe.name))

	def test_other_draft_for_same_scope_is_flagged(self):
		pe = self.make_run()
		other = self.make_run()
		self.assertIn(other.name, get_workbook(pe.name)["other_drafts"])

	def test_loading_writes_nothing(self):
		pe = self.make_run()
		watched = [
			"Salary Structure Assignment",
			"Additional Salary",
			"Salary Slip",
			"Payroll Workbook Change Log",
		]
		before = {d: frappe.db.sql(f"select count(*), max(modified) from `tab{d}`") for d in watched}
		pe_modified = frappe.db.get_value("Payroll Entry", pe.name, "modified")
		get_workbook(pe.name)
		after = {d: frappe.db.sql(f"select count(*), max(modified) from `tab{d}`") for d in watched}
		self.assertEqual(before, after)
		self.assertEqual(pe_modified, frappe.db.get_value("Payroll Entry", pe.name, "modified"))
