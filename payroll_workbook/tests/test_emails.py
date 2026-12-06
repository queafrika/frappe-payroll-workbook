from unittest.mock import patch

import frappe

from payroll_workbook.api import emails, lifecycle
from payroll_workbook.api.workbook import get_workbook
from payroll_workbook.tests.utils import PayrollTestCase


class TestEmails(PayrollTestCase):
	def setUp(self):
		super().setUp()
		for i in range(1, 20):
			frappe.db.set_value(
				"Employee",
				self.e(i),
				{"prefered_email": f"pw.emp{i}@example.com", "date_of_birth": "1990-05-04"},
			)
		self.national = frappe.get_meta("Employee").has_field("national_id")

	def test_password_policy(self):
		from payroll_workbook.engine.settings import get_settings

		s = get_settings("PW Test Kenya Ltd")
		pw, rule = emails.password_for(self.e(1), s)
		if self.national:
			self.assertEqual(pw, frappe.db.get_value("Employee", self.e(1), "national_id"))
			frappe.db.set_value("Employee", self.e(1), "national_id", "")
			frappe.clear_document_cache("Employee", self.e(1))
		pw, rule = emails.password_for(self.e(1), s)
		self.assertEqual(pw, "04051990")
		self.assertIn("DDMMYYYY", rule)

	def test_draft_and_final_send(self):
		pe = self.make_run()
		lifecycle.create_slips(pe.name)
		self.assertRaises(frappe.ValidationError, emails.send_payslips, pe.name, None, "final")
		with (
			patch("frappe.attach_print", return_value={"fname": "x.pdf", "fcontent": b"%PDF"}) as attach,
			patch("frappe.sendmail") as sendmail,
		):
			emails.send_payslips(pe.name, [self.e(1), self.e(2)], "draft")
		self.assertEqual(attach.call_count, 2)
		self.assertTrue(all(c.kwargs["password"] for c in attach.call_args_list))
		self.assertEqual(sendmail.call_count, 2)
		sent = sendmail.call_args_list[0].kwargs
		self.assertEqual(sent["reference_doctype"], "Salary Slip")
		self.assertIn("password", sent["message"].lower())
		self.assertNotIn(attach.call_args_list[0].kwargs["password"], sent["message"])
		slip = frappe.get_all(
			"Salary Slip",
			filters={"payroll_entry": pe.name, "employee": self.e(1)},
			fields=["pw_draft_sent_on", "pw_send_count", "pw_sent_to", "name"],
		)[0]
		self.assertTrue(slip.pw_draft_sent_on)
		self.assertEqual(slip.pw_send_count, 1)
		self.assertTrue(frappe.db.get_value("Payroll Entry", pe.name, "pw_review_deadline"))
		row = next(r for r in get_workbook(pe.name)["rows"] if r.employee == self.e(1))
		self.assertEqual(row.email, "Draft sent")

		from payroll_workbook.api.actions import apply_changes

		apply_changes(pe.name, [{"id": "1", "kind": "base", "employee": self.e(1), "value": 31000}])
		row = next(r for r in get_workbook(pe.name)["rows"] if r.employee == self.e(1))
		self.assertEqual(row.email, "Changed since draft sent")

	def test_watermark_only_on_drafts(self):
		pe = self.make_run()
		lifecycle.create_slips(pe.name)
		name = frappe.db.get_value("Salary Slip", {"payroll_entry": pe.name, "employee": self.e(1)})
		html = frappe.get_print("Salary Slip", name, print_format="Payslip (Workbook)")
		self.assertIn("DRAFT - FOR REVIEW", html)
		slip = frappe.get_doc("Salary Slip", name)
		slip.docstatus = 1
		html = frappe.get_print("Salary Slip", name, print_format="Payslip (Workbook)", doc=slip)
		self.assertNotIn("DRAFT - FOR REVIEW", html)

	def test_missing_email_is_skipped(self):
		pe = self.make_run()
		lifecycle.create_slips(pe.name)
		frappe.db.set_value("Employee", self.e(3), "prefered_email", "")
		frappe.clear_document_cache("Employee", self.e(3))
		res = emails.send_dialog(pe.name, "draft")
		self.assertIn(self.e(3), [s["employee"] for s in res["skipped"]])
		self.assertNotIn(self.e(3), res["ready"])
