import frappe
from frappe.tests import IntegrationTestCase

from payroll_workbook.tests import fixtures


class PayrollTestCase(IntegrationTestCase):
	"""Builds the Kenya fixture once; each test runs in its own savepoint."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		# HRMS's own email on submit needs a PDF renderer; the workbook sends its own
		frappe.db.set_single_value("Payroll Settings", "email_salary_slip_to_employee", 0)
		cls.emp = fixtures.setup()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("pw_test")

	def tearDown(self):
		frappe.db.rollback(save_point="pw_test")
		frappe.set_user("Administrator")
		frappe.local.message_log = []

	def e(self, i):
		return self.emp[i]["employee"]

	def make_run(self, **kw):
		return fixtures.payroll_entry(**kw)
