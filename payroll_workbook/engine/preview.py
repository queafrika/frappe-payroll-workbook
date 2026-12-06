import contextlib

import frappe
from frappe.utils import flt
from hrms.payroll.doctype.salary_slip import salary_slip as slip_module

from payroll_workbook.engine import trace as tracer

component_tables = ("earnings", "deductions", "employer_contributions")


class Overrides(frappe._dict):
	"""Staged edits for one employee, applied to the in-memory slip only."""

	def __init__(self, **kw):
		super().__init__(base=None, structure=None, removed=set(), amounts={}, added=[])
		self.update(kw)

	def __bool__(self):
		return bool(self.base is not None or self.structure or self.removed or self.amounts or self.added)


def slip_args(pe, employee):
	"""The same arguments HRMS's create_salary_slips_for_employees passes."""
	return {
		"doctype": "Salary Slip",
		"employee": employee,
		"salary_slip_based_on_timesheet": pe.salary_slip_based_on_timesheet,
		"payroll_frequency": pe.payroll_frequency,
		"start_date": pe.start_date,
		"end_date": pe.end_date,
		"company": pe.company,
		"posting_date": pe.posting_date,
		"deduct_tax_for_unsubmitted_tax_exemption_proof": pe.deduct_tax_for_unsubmitted_tax_exemption_proof,
		"payroll_entry": pe.name,
		"exchange_rate": pe.exchange_rate,
		"currency": pe.currency,
	}


@contextlib.contextmanager
def staged_additional_salaries(employee, overrides):
	original = slip_module.get_additional_salaries

	def with_staged(emp, start_date, end_date, component_type):
		rows = original(emp, start_date, end_date, component_type)
		if emp != employee or not overrides:
			return rows
		comp_type = "Earning" if component_type == "earnings" else "Deduction"
		out = []
		for r in rows:
			if r.name in overrides.removed:
				continue
			if r.name in overrides.amounts:
				r.amount = overrides.amounts[r.name]
			out.append(r)
		out += [frappe._dict(a) for a in overrides.added if a["type"] == comp_type]
		return out

	slip_module.get_additional_salaries = with_staged
	try:
		yield
	finally:
		slip_module.get_additional_salaries = original


def install_overrides(slip, pe, overrides):
	if overrides.structure:
		s = overrides.structure
		ssa = frappe.get_doc(
			{
				"doctype": "Salary Structure Assignment",
				"employee": slip.employee,
				"company": pe.company,
				"currency": pe.currency,
				"salary_structure": s["salary_structure"],
				"from_date": s["from_date"],
				"base": flt(s["base"]),
				"variable": flt(s.get("variable")),
				"income_tax_slab": s.get("income_tax_slab"),
				"payroll_payable_account": pe.payroll_payable_account,
			}
		)
		ssa.name = "staged"
		ssa.docstatus = 1

		def check_sal_struct():
			slip.salary_structure = s["salary_structure"]
			return slip.salary_structure

		def set_salary_structure_assignment():
			slip._salary_structure_assignment = frappe._dict(ssa.as_dict())

		slip.check_sal_struct = check_sal_struct
		slip.set_salary_structure_assignment = set_salary_structure_assignment
		slip._ssa_doc = ssa
		return

	if overrides.base is not None:
		original_set = slip.set_salary_structure_assignment

		def set_salary_structure_assignment():
			original_set()
			slip._salary_structure_assignment = frappe._dict(
				slip._salary_structure_assignment, base=flt(overrides.base)
			)

		def get_ssa_doc():
			if not getattr(slip, "_pw_ssa_doc", None):
				if not hasattr(slip, "_salary_structure_assignment"):
					slip.set_salary_structure_assignment()
				cached = frappe.get_cached_doc(
					"Salary Structure Assignment", slip._salary_structure_assignment.name
				)
				doc = frappe.get_doc(cached.as_dict())
				doc.base = flt(overrides.base)
				slip._pw_ssa_doc = doc
			return slip._pw_ssa_doc

		slip.set_salary_structure_assignment = set_salary_structure_assignment
		slip._get_ssa_doc = get_ssa_doc


def preview_employee(pe, employee, overrides=None):
	"""Runs HRMS's own slip validation in memory and returns what the slip would post."""
	overrides = overrides or Overrides()
	slip = frappe.new_doc("Salary Slip")
	slip.update(slip_args(pe, employee))
	slip.check_existing = lambda: None
	# year-to-date figures only feed the printed slip and cost a query each
	slip.compute_year_to_date = slip.compute_month_to_date = slip.compute_component_wise_year_to_date = (
		lambda: None
	)

	passes = {}
	original_add = slip.add_structure_components

	def add_structure_components(component_type):
		original_add(component_type)
		passes[component_type] = frappe._dict(slip.data)

	slip.add_structure_components = add_structure_components
	install_overrides(slip, pe, overrides)

	result = frappe._dict(employee=employee, error=None, staged=bool(overrides))
	savepoint = "pw_preview"
	muted = frappe.flags.mute_messages
	frappe.flags.mute_messages = True
	frappe.db.savepoint(savepoint)
	try:
		with staged_additional_salaries(employee, overrides):
			slip.run_method("before_validate")
			slip.run_method("validate")
	except Exception as e:
		result.error = clean_error(e)
	finally:
		frappe.db.rollback(save_point=savepoint)
		frappe.flags.mute_messages = muted
		frappe.local.message_log = []

	result.salary_structure = slip.get("salary_structure")
	ssa = getattr(slip, "_salary_structure_assignment", None)
	if result.salary_structure and ssa and not result.error:
		result.ssa = ssa.get("name")
		result.base = flt(ssa.get("base"))
	if result.error:
		return result

	result.update(
		payment_days=flt(slip.payment_days),
		total_working_days=flt(slip.total_working_days),
		leave_without_pay=flt(slip.leave_without_pay),
		absent_days=flt(slip.absent_days),
		gross_pay=flt(slip.gross_pay),
		total_deduction=flt(slip.total_deduction),
		net_pay=flt(slip.net_pay),
		rounded_total=flt(slip.rounded_total),
		total_loan_repayment=flt(slip.get("total_loan_repayment")),
	)
	result.components = collect_components(slip)
	result.statistical = collect_statistical(slip, passes)
	result.traces = tracer.from_preview(slip, passes, result)
	result.data = frappe._dict(passes.get("earnings") or {})
	for k, v in (passes.get("deductions") or {}).items():
		# the deductions pass re-seeds every abbreviation with 0; keep earnings-pass values
		if v or k not in result.data:
			result.data[k] = v
	return result


def collect_components(slip):
	out = {}
	for table in component_tables:
		for row in slip.get(table):
			c = out.setdefault(
				row.salary_component,
				frappe._dict(
					table=table,
					abbr=row.abbr,
					amount=0,
					default_amount=0,
					additional_amount=0,
					additional_salary=[],
					depends_on_payment_days=row.depends_on_payment_days,
				),
			)
			c.amount += flt(row.amount)
			c.default_amount += flt(row.default_amount)
			c.additional_amount += flt(row.additional_amount)
			if row.additional_salary:
				c.additional_salary.append(row.additional_salary)
	return out


def collect_statistical(slip, passes):
	out = {}
	evaluated = getattr(slip, "_evaluated_components", None) or {}
	for table in ("earnings", "deductions"):
		data = passes.get(table) or {}
		for row in evaluated.get(table) or []:
			if row.statistical_component and row.abbr in data:
				out[row.salary_component] = flt(data[row.abbr])
	return out


def clean_error(e):
	message = str(e) or e.__class__.__name__
	return frappe.utils.strip_html(message)[:300]


def preview_many(pe, employees, overrides_by_employee=None):
	overrides_by_employee = overrides_by_employee or {}
	return {e: preview_employee(pe, e, overrides_by_employee.get(e)) for e in employees}
