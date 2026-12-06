import frappe

from payroll_workbook.api.actions import apply_changes
from payroll_workbook.api.workbook import get_workbook
from payroll_workbook.tests.utils import PayrollTestCase


def make_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"roles": [{"role": r} for r in roles],
			}
		).insert()
	return email


class TestPermissions(PayrollTestCase):
	def test_missing_right_gives_read_only(self):
		from frappe.permissions import add_permission

		pe = self.make_run()
		role = "PW Payroll Viewer"
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert()
		for doctype in (
			"Payroll Entry",
			"Employee",
			"Salary Slip",
			"Salary Structure Assignment",
			"Additional Salary",
			"Salary Structure",
			"Salary Component",
		):
			add_permission(doctype, role)
		user = make_user("pw.viewer@example.com", [role])
		frappe.set_user(user)
		wb = get_workbook(pe.name)
		self.assertIn({"doctype": "Payroll Entry", "right": "write"}, wb["permissions"]["missing"])
		self.assertFalse(wb["permissions"]["can_edit"])
		self.assertTrue(wb["permissions"]["missing"])
		self.assertTrue(all(not r.ed for r in wb["rows"]))
		self.assertRaises(
			frappe.PermissionError,
			apply_changes,
			pe.name,
			[{"id": "1", "kind": "base", "employee": self.e(10), "value": 1}],
		)

	def test_branch_restricted_user_sees_only_their_rows(self):
		for b in ("PW Nairobi", "PW Mombasa"):
			if not frappe.db.exists("Branch", b):
				frappe.get_doc({"doctype": "Branch", "branch": b}).insert()
		for i in range(1, 20):
			frappe.db.set_value("Employee", self.e(i), "branch", "PW Nairobi" if i <= 5 else "PW Mombasa")
		pe = self.make_run()
		user = make_user("pw.branch@example.com", ["HR Manager"])
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Branch",
				"for_value": "PW Nairobi",
				"apply_to_all_doctypes": 1,
			}
		).insert()
		frappe.set_user(user)
		wb = get_workbook(pe.name)
		self.assertEqual({r.employee for r in wb["rows"] if r.in_run}, {self.e(i) for i in range(1, 6)})

	def test_stock_hr_manager_can_edit_and_is_told_what_is_missing(self):
		from payroll_workbook.api.workbook import plan_changes

		pe = self.make_run()
		frappe.set_user(make_user("pw.hrm@example.com", ["HR Manager"]))
		wb = get_workbook(pe.name)
		self.assertTrue(wb["permissions"]["can_edit"], wb["permissions"]["missing"])
		self.assertNotIn("amend", {m["right"] for m in wb["permissions"]["missing"]})

		base = {"id": "1", "kind": "base", "employee": self.e(10), "value": 123456}
		self.assertEqual(plan_changes(pe.name, [base])["errors"], [])

		remove = {
			"id": "2",
			"kind": "additional",
			"employee": self.e(2),
			"component": "PW Commission",
			"value": 0,
			"mode": "remove",
			"target": self.emp[2]["commission"],
		}
		errors = plan_changes(pe.name, [remove])["errors"]
		if frappe.has_permission("Additional Salary", "cancel"):
			self.assertEqual(errors, [])
		else:
			self.assertTrue(any("Additional Salary cancel" in e["message"] for e in errors), errors)
