"""Turns staged edits into HRMS document actions and the matching preview overrides.

A change is a dict sent by the grid:
  {id, kind: "base", employee, value}
  {id, kind: "structure", employee, salary_structure, base, from_date, income_tax_slab}
  {id, kind: "additional", employee, component, value, mode, target, from_date, to_date, overwrite,
   source, source_ref, fields, note}
  {id, kind: "exclude", employee}
Additional modes: one_off, recurring, change, remove, add_another, from_now, this_month.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from payroll_workbook.engine.preview import Overrides

additional_modes = {"one_off", "recurring", "change", "remove", "add_another", "from_now", "this_month"}


class Plan(frappe._dict):
	def __init__(self):
		super().__init__(actions=[], overrides={}, errors=[], employees=[])

	def add(self, change, type, **kw):
		a = frappe._dict(
			type=type, change=change.get("id"), employee=change.get("employee"), note=change.get("note")
		)
		a.update(kw)
		self.actions.append(a)
		return a

	def error(self, change, message):
		self.errors.append(
			{"change": change.get("id"), "employee": change.get("employee"), "message": message}
		)

	def overrides_for(self, employee):
		if employee not in self.overrides:
			self.overrides[employee] = Overrides()
		if employee not in self.employees:
			self.employees.append(employee)
		return self.overrides[employee]


def plan(run, changes):
	p = Plan()
	if run.locked:
		p.errors.append({"message": _("This payroll is locked. Cancel and amend it to make changes.")})
		return p
	ordered = sorted(
		changes or [], key=lambda c: {"structure": 0, "exclude": 1, "base": 2}.get(c.get("kind"), 3)
	)
	for change in ordered:
		change = frappe._dict(change)
		if change.employee not in run.employees:
			p.error(change, _("Employee {0} is not in this workbook.").format(change.employee))
			continue
		handler = {
			"base": plan_base,
			"structure": plan_structure,
			"additional": plan_additional,
			"exclude": plan_exclude,
		}.get(change.kind)
		if not handler:
			p.error(change, _("Unknown change {0}.").format(change.kind))
			continue
		handler(run, p, change)

	if run.stage == "slips_created":
		for employee in p.employees:
			slip = run.slips.get(employee)
			if slip and slip.docstatus == 0:
				p.add(
					frappe._dict(employee=employee),
					"slip_rebuild",
					doctype="Salary Slip",
					name=slip.name,
					label=_("Rebuild draft salary slip"),
				)
	check_rights(p)
	return p


def check_rights(p):
	from payroll_workbook.api.permissions import missing_for_action

	for a in p.actions:
		missing = missing_for_action(a.type)
		if missing:
			what = f"{a.doctype} {a.name}" if a.get("name") else a.get("doctype") or ""
			p.errors.append(
				{
					"change": a.change,
					"employee": a.employee,
					"message": _("{0} needs {1}, which you do not have.").format(
						what.strip(), ", ".join(missing)
					),
				}
			)


def service_start(run, employee):
	joined = run.employees[employee].date_of_joining
	return max(run.start_date, getdate(joined)) if joined else run.start_date


def service_date(run, employee):
	"""A payroll date inside the period and the employee's service, or the slip will not pick it up."""
	e = run.employees[employee]
	date = run.end_date
	if e.relieving_date:
		date = min(date, getdate(e.relieving_date))
	return max(date, service_start(run, employee))


def used_by_submitted_slip(employee, salary_structure, from_date):
	return frappe.db.get_value(
		"Salary Slip",
		{
			"employee": employee,
			"docstatus": 1,
			"salary_structure": salary_structure,
			"end_date": [">=", from_date],
		},
		"name",
	)


def plan_base(run, p, change):
	value = flt(change.value)
	ov = p.overrides_for(change.employee)
	if ov.structure:
		ov.structure["base"] = value
		for a in p.actions:
			if a.employee == change.employee and a.type in ("ssa_create", "ssa_amend"):
				a.values["base"] = value
		return
	ssa = run.assignments.get(change.employee)
	if not ssa:
		p.error(change, _("Assign a structure first."))
		return
	if value < 0:
		p.error(change, _("Base cannot be negative."))
		return
	if getdate(ssa.from_date) >= run.start_date:
		slip = used_by_submitted_slip(change.employee, ssa.salary_structure, ssa.from_date)
		if slip:
			p.error(
				change, _("{0} is used by submitted slip {1}; it cannot be cancelled.").format(ssa.name, slip)
			)
			return
		p.add(
			change,
			"ssa_amend",
			doctype="Salary Structure Assignment",
			name=ssa.name,
			values={"base": value},
			old=flt(ssa.base),
			new=value,
			component="Base",
			label=_("{0} will be cancelled and replaced with Base {1}.").format(ssa.name, fmt(value)),
		)
	else:
		start = service_start(run, change.employee)
		p.add(
			change,
			"ssa_create",
			doctype="Salary Structure Assignment",
			copy_from=ssa.name,
			values={"from_date": start, "base": value, "salary_structure": ssa.salary_structure},
			old=flt(ssa.base),
			new=value,
			component="Base",
			label=_(
				"A new Salary Structure Assignment from {0} with Base {1} will replace {2} (Base {3}). The old one stays for earlier months."
			).format(frappe.format_value(start, "Date"), fmt(value), ssa.name, fmt(ssa.base)),
		)
	ov.base = value


def plan_structure(run, p, change):
	s = frappe.db.get_value(
		"Salary Structure",
		change.salary_structure,
		["name", "docstatus", "is_active", "company", "payroll_frequency"],
		as_dict=True,
	)
	if not s or s.docstatus != 1 or s.is_active != "Yes":
		p.error(
			change, _("{0} is not an active, submitted salary structure.").format(change.salary_structure)
		)
		return
	if s.company != run.pe.company:
		p.error(change, _("{0} belongs to another company.").format(s.name))
		return
	if not run.pe.salary_slip_based_on_timesheet and s.payroll_frequency != run.pe.payroll_frequency:
		p.error(
			change,
			_("{0} is paid {1}, this run is {2}.").format(
				s.name, s.payroll_frequency, run.pe.payroll_frequency
			),
		)
		return
	start = service_start(run, change.employee)
	from_date = getdate(change.from_date) if change.from_date else start
	if from_date > start:
		p.error(
			change,
			_("From Date cannot be after {0}, or it would not affect this run.").format(
				frappe.format_value(start, "Date")
			),
		)
		return
	joined = run.employees[change.employee].date_of_joining
	if joined and from_date < getdate(joined):
		p.error(change, _("From Date cannot be before the joining date."))
		return

	current = run.assignments.get(change.employee)
	base = flt(change.base) if change.base not in (None, "") else flt(current.base if current else 0)
	values = {"salary_structure": s.name, "base": base, "from_date": from_date}
	if change.income_tax_slab:
		values["income_tax_slab"] = change.income_tax_slab
	same_day = next(
		(a for a in run.all_assignments.get(change.employee, []) if getdate(a.from_date) == from_date), None
	)
	old_label = f"{current.salary_structure} ({fmt(current.base)})" if current else _("None")
	if same_day:
		slip = used_by_submitted_slip(change.employee, same_day.salary_structure, from_date)
		if slip:
			p.error(
				change,
				_("{0} is used by submitted slip {1}; it cannot be cancelled.").format(same_day.name, slip),
			)
			return
		p.add(
			change,
			"ssa_amend",
			doctype="Salary Structure Assignment",
			name=same_day.name,
			values=values,
			component="Salary Structure",
			old=old_label,
			new=f"{s.name} ({fmt(base)})",
			label=_("{0} will be cancelled and replaced with {1}, Base {2}.").format(
				same_day.name, s.name, fmt(base)
			),
		)
	else:
		p.add(
			change,
			"ssa_create",
			doctype="Salary Structure Assignment",
			copy_from=current.name if current else None,
			values=values,
			component="Salary Structure",
			old=old_label,
			new=f"{s.name} ({fmt(base)})",
			label=_("Assign {0} from {1} with Base {2}.").format(
				s.name, frappe.format_value(from_date, "Date"), fmt(base)
			),
		)

	if not run.employees[change.employee].in_run:
		p.add(
			change,
			"pe_add_employee",
			doctype="Payroll Entry",
			name=run.pe.name,
			label=_("Add {0} to this run.").format(run.employees[change.employee].employee_name),
		)

	ov = p.overrides_for(change.employee)
	ov.structure = {
		"salary_structure": s.name,
		"base": base,
		"from_date": from_date,
		"income_tax_slab": change.income_tax_slab or (current.income_tax_slab if current else None),
		"variable": current.variable if current else 0,
	}


def plan_exclude(run, p, change):
	if run.stage != "draft":
		p.error(change, _("Employees can only be removed while the Payroll Entry is a draft."))
		return
	if not run.employees[change.employee].in_run:
		return
	p.add(
		change,
		"pe_remove_employee",
		doctype="Payroll Entry",
		name=run.pe.name,
		label=_("Remove {0} from this run.").format(run.employees[change.employee].employee_name),
	)


def plan_additional(run, p, change):
	mode = change.mode
	if mode not in additional_modes:
		p.error(change, _("Choose what to do with {0}.").format(change.component))
		return
	if not run.employees[change.employee].in_run:
		p.error(change, _("Add the employee to the run first."))
		return
	if (
		not run.assignments.get(change.employee)
		and not p.overrides.get(change.employee, Overrides()).structure
	):
		p.error(change, _("Assign a structure first."))
		return
	comp = frappe.db.get_value(
		"Salary Component", change.component, ["name", "type", "disabled"], as_dict=True
	)
	if not comp or comp.disabled:
		p.error(change, _("{0} is not an enabled salary component.").format(change.component))
		return

	value = flt(change.value)
	if value < 0:
		p.error(change, _("Amount cannot be negative."))
		return
	target = None
	if change.target:
		target = run.additional.get(change.target)
		if not target or target.employee != change.employee:
			p.error(
				change,
				_("{0} is not an Additional Salary of this employee in this period.").format(change.target),
			)
			return
		if target.ref_doctype:
			p.error(
				change,
				_("{0} comes from {1} {2}; change it there.").format(
					target.name, target.ref_doctype, target.ref_docname
				),
			)
			return
	if mode in ("change", "remove", "from_now", "this_month") and not target:
		p.error(change, _("Pick the Additional Salary to change."))
		return
	if mode in ("from_now", "this_month") and not target.is_recurring:
		p.error(change, _("{0} is not recurring.").format(target.name))
		return

	ov = p.overrides_for(change.employee)
	base = {
		"employee": change.employee,
		"component": change.component,
		"old": flt(target.amount) if target else None,
		"new": value,
	}

	def create(values, label):
		values = dict(values)
		values.setdefault("overwrite_salary_structure_amount", cint(change.overwrite))
		values.update(
			salary_component=change.component,
			amount=values.get("amount", value),
			pw_source=change.source or "Workbook",
			pw_source_ref=change.source_ref,
		)
		a = p.add(
			change,
			"as_create",
			doctype="Additional Salary",
			values=values,
			fields=change.fields or {},
			label=label,
			**base,
		)
		if covers_period(run, values):
			ov.added.append(
				{
					"name": f"staged-{change.id}-{len(p.actions)}",
					"component": change.component,
					"type": comp.type,
					"amount": flt(values["amount"]),
					"is_recurring": cint(values.get("is_recurring")),
					"overwrite": cint(values["overwrite_salary_structure_amount"]),
					"deduct_full_tax_on_selected_payroll_date": 0,
					"ref_doctype": None,
				}
			)
		return a

	def end(doc):
		if getdate(doc.from_date) >= run.start_date and not used_by_slip(doc.name):
			p.add(
				change,
				"as_cancel",
				doctype="Additional Salary",
				name=doc.name,
				label=_("Cancel {0}.").format(doc.name),
				**base,
			)
		else:
			p.add(
				change,
				"as_disable",
				doctype="Additional Salary",
				name=doc.name,
				label=_("End {0}; earlier months keep it.").format(doc.name),
				**base,
			)
		ov.removed.add(doc.name)

	if mode == "one_off" or mode == "add_another":
		if not value:
			p.error(change, _("Enter an amount."))
			return
		if mode == "add_another" and target and target.overwrite:
			p.error(
				change,
				_("{0} overwrites the structure amount, so another one cannot be added.").format(target.name),
			)
			return
		create(
			{"is_recurring": 0, "payroll_date": service_date(run, change.employee)},
			_("Create one-off {0} of {1}.").format(change.component, fmt(value)),
		)
	elif mode == "recurring":
		if not value:
			p.error(change, _("Enter an amount."))
			return
		from_date = getdate(change.from_date or service_start(run, change.employee))
		to_date = getdate(change.to_date) if change.to_date else None
		if not to_date or to_date < from_date:
			p.error(change, _("Recurring needs a To Date after the From Date."))
			return
		create(
			{"is_recurring": 1, "from_date": from_date, "to_date": to_date},
			_("Create recurring {0} of {1} from {2} to {3}.").format(
				change.component,
				fmt(value),
				frappe.format_value(from_date, "Date"),
				frappe.format_value(to_date, "Date"),
			),
		)
	elif mode == "change":
		if target.is_recurring:
			p.error(
				change,
				_("{0} is recurring; choose from this month on, or this month only.").format(target.name),
			)
			return
		if not value:
			mode = "remove"
		else:
			p.add(
				change,
				"as_amend",
				doctype="Additional Salary",
				name=target.name,
				values={"amount": value},
				fields=change.fields or {},
				label=_("{0} will be cancelled and amended with {1}.").format(target.name, fmt(value)),
				**base,
			)
			ov.amounts[target.name] = value
	if mode == "remove":
		if target.is_recurring:
			end(target)
		elif used_by_slip(target.name):
			p.error(change, _("{0} is used by a submitted slip.").format(target.name))
		else:
			p.add(
				change,
				"as_cancel",
				doctype="Additional Salary",
				name=target.name,
				label=_("Cancel {0}?").format(target.name),
				**base,
			)
			ov.removed.add(target.name)
	elif mode == "from_now":
		end(target)
		if value:
			create(
				{
					"is_recurring": 1,
					"from_date": service_start(run, change.employee),
					"to_date": target.to_date,
					"overwrite_salary_structure_amount": target.overwrite,
				},
				_("New recurring {0} of {1} from this period to {2}.").format(
					change.component, fmt(value), frappe.format_value(target.to_date, "Date")
				),
			)
	elif mode == "this_month":
		end(target)
		if value:
			create(
				{"is_recurring": 0, "payroll_date": service_date(run, change.employee)},
				_("One-off {0} of {1} for this period.").format(change.component, fmt(value)),
			)
		next_start = add_days(run.end_date, 1)
		if getdate(target.to_date) >= getdate(next_start):
			create(
				{
					"is_recurring": 1,
					"from_date": next_start,
					"to_date": target.to_date,
					"amount": flt(target.amount),
				},
				_("Recurring {0} of {1} again from {2}.").format(
					change.component, fmt(target.amount), frappe.format_value(next_start, "Date")
				),
			)


def covers_period(run, values):
	if cint(values.get("is_recurring")):
		return getdate(values["from_date"]) <= run.end_date <= getdate(values["to_date"])
	return run.start_date <= getdate(values["payroll_date"]) <= run.end_date


def used_by_slip(additional_salary):
	return frappe.db.exists(
		"Salary Detail", {"additional_salary": additional_salary, "parenttype": "Salary Slip", "docstatus": 1}
	)


def fmt(value):
	return frappe.format_value(flt(value), {"fieldtype": "Float", "precision": 2})


def summary(p):
	"""Counts for the Review dialog: create 2 Salary Structure Assignments, cancel 1, ..."""
	verbs = {
		"ssa_create": ("Create", "Salary Structure Assignment"),
		"ssa_amend": ("Amend", "Salary Structure Assignment"),
		"as_create": ("Create", "Additional Salary"),
		"as_amend": ("Amend", "Additional Salary"),
		"as_cancel": ("Cancel", "Additional Salary"),
		"as_disable": ("End", "Additional Salary"),
		"slip_rebuild": ("Rebuild", "draft Salary Slip"),
		"pe_add_employee": ("Add", "employee to the run"),
		"pe_remove_employee": ("Remove", "employee from the run"),
	}
	counts = {}
	for a in p.actions:
		key = verbs[a.type]
		counts[key] = counts.get(key, 0) + 1
	return [{"verb": v, "doctype": d, "count": n} for (v, d), n in counts.items()]
