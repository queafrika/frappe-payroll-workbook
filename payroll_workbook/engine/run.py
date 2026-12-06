import frappe
from frappe.utils import add_days, getdate

stage_labels = {
	"draft": "Draft",
	"creating": "Creating slips",
	"slips_created": "Slips created",
	"slips_submitted": "Slips submitted",
	"paid": "Paid",
	"cancelled": "Cancelled",
}
locked_stages = {"creating", "slips_submitted", "paid", "cancelled"}

employee_fields = [
	"name",
	"employee_name",
	"status",
	"company",
	"branch",
	"department",
	"designation",
	"grade",
	"payroll_cost_center",
	"date_of_joining",
	"relieving_date",
	"salary_mode",
	"bank_name",
	"bank_ac_no",
	"prefered_email",
	"modified",
]


def get_stage(pe):
	if pe.docstatus == 2:
		return "cancelled"
	if pe.docstatus == 0:
		return "draft"
	if not pe.salary_slips_created:
		return "creating"
	if not pe.salary_slips_submitted:
		return "slips_created"
	if pe.has_bank_entries().get("has_bank_entries"):
		return "paid"
	return "slips_submitted"


class Run:
	"""Everything the workbook reads for one Payroll Entry, loaded in a few bulk queries."""

	def __init__(self, payroll_entry, extra_employee_fields=None):
		self.pe = frappe.get_doc("Payroll Entry", payroll_entry)
		self.pe.check_permission("read")
		self.stage = get_stage(self.pe)
		self.locked = self.stage in locked_stages
		self.start_date = getdate(self.pe.start_date)
		self.end_date = getdate(self.pe.end_date)
		self.extra_employee_fields = [f for f in (extra_employee_fields or []) if f not in employee_fields]

		self.run_employees = [r.employee for r in self.pe.employees]
		self.load_employees()
		self.load_assignments()
		self.load_additional_salaries()
		self.load_slips()

	@property
	def employee_names(self):
		return list(self.employees)

	def load_employees(self):
		meta = frappe.get_meta("Employee")
		fields = employee_fields + [f for f in self.extra_employee_fields if meta.has_field(f)]
		readable = frappe.get_list(
			"Employee",
			filters={"name": ["in", self.run_employees or [""]]},
			fields=fields,
			limit_page_length=0,
		)
		by_name = {e.name: e for e in readable}
		# keep the Payroll Entry's order; rows the user may not read are left out
		self.employees = {name: by_name[name] for name in self.run_employees if name in by_name}
		for e in self.employees.values():
			e.in_run = 1

		self.unassigned = []
		if self.stage == "draft":
			for e in self.get_unassigned(fields):
				e.in_run = 0
				self.employees[e.name] = e
				self.unassigned.append(e.name)

	def get_unassigned(self, fields):
		"""Active employees in the run's scope with no salary structure at all."""
		filters = {
			"company": self.pe.company,
			"status": "Active",
			"date_of_joining": ["<=", self.end_date],
			"name": ["not in", self.run_employees or [""]],
		}
		for f in ("branch", "department", "designation", "grade"):
			if self.pe.get(f):
				filters[f] = self.pe.get(f)
		candidates = frappe.get_list("Employee", filters=filters, fields=fields, limit_page_length=0)
		if not candidates:
			return []
		assigned = set(
			frappe.get_all(
				"Salary Structure Assignment",
				filters={
					"employee": ["in", [c.name for c in candidates]],
					"docstatus": 1,
					"from_date": ["<=", self.end_date],
				},
				pluck="employee",
			)
		)
		return [c for c in candidates if c.name not in assigned and not self.relieved_before(c)]

	def relieved_before(self, e):
		return e.relieving_date and getdate(e.relieving_date) < self.start_date

	def load_assignments(self):
		"""Latest submitted assignment on or before the period end, the one HRMS picks."""
		self.assignments = {}
		self.all_assignments = {}
		if not self.employees:
			return
		rows = frappe.get_list(
			"Salary Structure Assignment",
			filters={
				"employee": ["in", self.employee_names],
				"docstatus": 1,
				"from_date": ["<=", self.end_date],
			},
			fields=[
				"name",
				"employee",
				"salary_structure",
				"from_date",
				"base",
				"variable",
				"income_tax_slab",
				"payroll_payable_account",
				"currency",
				"modified",
			],
			order_by="from_date desc",
			limit_page_length=0,
		)
		for r in rows:
			self.all_assignments.setdefault(r.employee, []).append(r)
			self.assignments.setdefault(r.employee, r)

	def load_additional_salaries(self):
		self.additional = {}
		self.additional_by_employee = {}
		if not self.employees:
			return
		meta = frappe.get_meta("Additional Salary")
		fields = [
			"name",
			"employee",
			"salary_component",
			"type",
			"amount",
			"is_recurring",
			"payroll_date",
			"from_date",
			"to_date",
			"overwrite_salary_structure_amount as overwrite",
			"ref_doctype",
			"ref_docname",
			"modified",
		]
		fields += [f for f in ("pw_source", "pw_source_ref") if meta.has_field(f)]
		rows = frappe.get_list(
			"Additional Salary",
			filters={"employee": ["in", self.employee_names], "docstatus": 1, "disabled": 0},
			or_filters=[
				["payroll_date", "between", [self.start_date, self.end_date]],
				["to_date", ">=", self.end_date],
			],
			fields=fields,
			limit_page_length=0,
		)
		for r in rows:
			if r.is_recurring and not (getdate(r.from_date) <= self.end_date <= getdate(r.to_date)):
				continue
			if not r.is_recurring and not (
				r.payroll_date and self.start_date <= getdate(r.payroll_date) <= self.end_date
			):
				continue
			self.additional[r.name] = r
			self.additional_by_employee.setdefault(r.employee, []).append(r)

	def load_slips(self):
		self.slips = {}
		if self.stage in ("draft", "cancelled") or not self.employees:
			return
		meta = frappe.get_meta("Salary Slip")
		fields = [
			"name",
			"employee",
			"docstatus",
			"salary_structure",
			"gross_pay",
			"total_deduction",
			"net_pay",
			"rounded_total",
			"total_loan_repayment",
			"payment_days",
			"total_working_days",
			"leave_without_pay",
			"absent_days",
			"creation",
			"modified",
		]
		fields += [
			f
			for f in ("pw_draft_sent_on", "pw_final_sent_on", "pw_sent_to", "pw_send_count")
			if meta.has_field(f)
		]
		slips = frappe.get_list(
			"Salary Slip",
			filters={
				"payroll_entry": self.pe.name,
				"docstatus": ["!=", 2],
				"employee": ["in", self.employee_names],
			},
			fields=fields,
			limit_page_length=0,
		)
		for s in slips:
			s.earnings, s.deductions, s.employer_contributions = [], [], []
			self.slips[s.employee] = s
		if not slips:
			return
		by_name = {s.name: s for s in slips}
		details = frappe.get_all(
			"Salary Detail",
			filters={"parent": ["in", list(by_name)], "parenttype": "Salary Slip"},
			fields=[
				"parent",
				"parentfield",
				"salary_component",
				"abbr",
				"amount",
				"default_amount",
				"additional_amount",
				"additional_salary",
				"depends_on_payment_days",
				"do_not_include_in_total",
				"statistical_component",
				"idx",
			],
			order_by="idx asc",
		)
		for d in details:
			by_name[d.parent][d.parentfield].append(d)
		failed = frappe.get_all(
			"Email Queue",
			filters={
				"reference_doctype": "Salary Slip",
				"reference_name": ["in", list(by_name)],
				"status": "Error",
			},
			pluck="reference_name",
		)
		for name in failed:
			by_name[name].email_failed = 1

	def is_slip_source(self):
		return self.stage in ("slips_created", "slips_submitted", "paid", "creating")

	def next_period_start(self):
		return add_days(self.end_date, 1)


def structure_doc(name, cache):
	if name not in cache:
		cache[name] = frappe.get_cached_doc("Salary Structure", name)
	return cache[name]
