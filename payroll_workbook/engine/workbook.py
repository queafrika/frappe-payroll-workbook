import frappe
from frappe.utils import cstr, flt

from payroll_workbook.engine import trace as tracer
from payroll_workbook.engine.formula import evaluate
from payroll_workbook.engine.run import structure_doc

money = 0.005


def component_meta(name, cache):
	if name not in cache:
		cache[name] = frappe.get_cached_value(
			"Salary Component",
			name,
			[
				"name",
				"type",
				"salary_component_abbr",
				"variable_based_on_taxable_salary",
				"statistical_component",
				"depends_on_payment_days",
			],
			as_dict=True,
		) or frappe._dict(name=name)
	return cache[name]


class Builder:
	def __init__(self, run, settings, previews=None, previous=None, can_edit=True, overrides=None):
		self.run = run
		self.settings = settings
		self.previews = previews or {}
		self.previous = previous
		self.can_edit = can_edit and not run.locked
		self.overrides = overrides or {}
		self.structures = {}
		self.components = {}

	def prime(self):
		"""Knows every component in the run before any row decides what is editable."""
		for ssa in self.run.assignments.values():
			s = structure_doc(ssa.salary_structure, self.structures)
			for row in s.earnings + s.deductions:
				self.note_component(row.salary_component, row.parentfield)
		for a in self.run.additional.values():
			self.note_component(a.salary_component, "earnings" if a.type == "Earning" else "deductions")
		for o in self.overrides.values():
			if o.structure:
				s = structure_doc(o.structure["salary_structure"], self.structures)
				for row in s.earnings + s.deductions:
					self.note_component(row.salary_component, row.parentfield)

	def rows(self, employees=None):
		self.prime()
		rows = [self.row(e) for e in (employees or self.run.employee_names)]
		for r in rows:
			self.fill_employer_cost(r)
			self.fill_editable(r)
			r.pop("data", None)
		return rows

	def row(self, employee):
		run = self.run
		e = run.employees[employee]
		preview = self.previews.get(employee)
		slip = run.slips.get(employee)
		ssa = run.assignments.get(employee)
		staged = bool(preview and preview.staged)

		r = frappe._dict(
			id=employee,
			employee=employee,
			employee_name=e.employee_name,
			status=e.status,
			branch=e.branch,
			department=e.department,
			designation=e.designation,
			cost_center=e.payroll_cost_center,
			salary_mode=e.salary_mode,
			in_run=e.in_run,
			salary_structure=ssa.salary_structure if ssa else None,
			ssa=ssa.name if ssa else None,
			ssa_from=cstr(ssa.from_date) if ssa else None,
			base=flt(ssa.base) if ssa else None,
			v={},
			t={},
			ed={},
			ro={},
			error=None,
			staged=staged,
			mods={},
		)
		if ssa:
			r.mods[f"Salary Structure Assignment:{ssa.name}"] = cstr(ssa.modified)
		for a in run.additional_by_employee.get(employee, []):
			r.mods[f"Additional Salary:{a.name}"] = cstr(a.modified)

		source = None
		if slip and not staged:
			source = "slip"
			self.fill_from_slip(r, slip, preview)
		elif preview:
			source = "preview"
			self.fill_from_preview(r, preview)
		r.source = source
		if slip:
			r.slip = slip.name
			r.slip_status = "Submitted" if slip.docstatus == 1 else "Draft"
			r.mods[f"Salary Slip:{slip.name}"] = cstr(slip.modified)
			r.email = email_status(slip)
			if staged:
				r.out_of_date = 1
		self.fill_variance(r)
		return r

	def fill_from_preview(self, r, p):
		if p.error:
			r.error = p.error
		if p.salary_structure:
			r.salary_structure = p.salary_structure
		if p.get("ssa"):
			r.ssa = p.ssa
			r.base = p.base
		if p.error:
			return
		r.v["base"] = r.base
		r.v["payment_days"] = p.payment_days
		r.v["working_days"] = p.total_working_days
		for name, c in p.components.items():
			r.v[f"c:{name}"] = flt(c.amount)
			r.t[f"c:{name}"] = p.traces.get(name)
			self.note_component(name, c.table)
		for name, value in p.statistical.items():
			r.v[f"c:{name}"] = flt(value)
			r.t[f"c:{name}"] = p.traces.get(name)
		self.fill_structure_blanks(r)
		r.v["gross_pay"] = p.gross_pay
		r.v["total_deduction"] = p.total_deduction
		r.v["net_pay"] = p.net_pay
		if p.total_loan_repayment:
			r.v["loan_repayment"] = p.total_loan_repayment
		for k in ("base", "payment_days", "gross_pay", "total_deduction", "net_pay"):
			if p.traces.get(k):
				r.t[k] = p.traces[k]
		r.data = frappe._dict(p.data)

	def fill_from_slip(self, r, slip, preview):
		structure = structure_doc(slip.salary_structure, self.structures) if slip.salary_structure else None
		components, statistical, traces, data = tracer.from_slip(slip, structure, {"base": r.base})
		r.salary_structure = slip.salary_structure
		r.v["base"] = r.base
		r.v["payment_days"] = flt(slip.payment_days)
		r.v["working_days"] = flt(slip.total_working_days)
		for name, c in components.items():
			r.v[f"c:{name}"] = flt(c.amount)
			self.note_component(name, c.table)
		for name, value in statistical.items():
			r.v[f"c:{name}"] = flt(value)
		self.fill_structure_blanks(r)
		r.v["gross_pay"] = flt(slip.gross_pay)
		r.v["total_deduction"] = flt(slip.total_deduction)
		r.v["net_pay"] = flt(slip.net_pay)
		if flt(slip.total_loan_repayment):
			r.v["loan_repayment"] = flt(slip.total_loan_repayment)

		use_preview = preview and not preview.error and slip.docstatus == 0
		source_traces = preview.traces if use_preview else traces
		for k, t in source_traces.items():
			key = k if k in ("base", "payment_days", "gross_pay", "total_deduction", "net_pay") else f"c:{k}"
			r.t[key] = t
		r.data = frappe._dict(preview.data) if use_preview else data
		if use_preview and abs(flt(preview.net_pay) - flt(slip.net_pay)) > money:
			r.out_of_date = 1
			r.preview_net = flt(preview.net_pay)

	def fill_structure_blanks(self, r):
		"""Components the structure has but the slip left out show 0; others stay blank."""
		if not r.salary_structure:
			return
		s = structure_doc(r.salary_structure, self.structures)
		for row in s.earnings + s.deductions:
			key = f"c:{row.salary_component}"
			if key not in r.v and not row.statistical_component:
				r.v[key] = 0
			self.note_component(
				row.salary_component, "earnings" if row.parentfield == "earnings" else "deductions"
			)

	def note_component(self, name, table):
		self.components.setdefault(name, table)

	def fill_employer_cost(self, r):
		if not self.settings.enable_employer_cost or r.error or "net_pay" not in r.v:
			return
		total = flt(r.v.get("gross_pay"))
		for key in [k for k in r.v if k.startswith("c:")]:
			name = key[2:]
			if self.components.get(name) == "employer_contributions":
				total += flt(r.v[key])
		data = r.get("data") or {}
		for row in self.settings.employer_contributions:
			try:
				value = evaluate(row["formula"], data)
			except Exception:
				value = None
			r.v[f"x:{row['label']}"] = value
			r.t[f"x:{row['label']}"] = {"k": "formula", "f": row["formula"], "v": [], "r": flt(value)}
			total += flt(value)
		r.v["total_cost"] = total

	def fill_variance(self, r):
		if not self.previous:
			return
		prev = self.previous["employees"].get(r.employee)
		if not prev:
			return
		r.prev = prev
		r.v["last_net"] = prev["net_pay"]
		if "net_pay" in r.v:
			change = flt(r.v["net_pay"]) - flt(prev["net_pay"])
			r.v["change"] = change
			r.v["change_pct"] = (change / flt(prev["net_pay"]) * 100) if flt(prev["net_pay"]) else None

	def fill_editable(self, r):
		if not self.can_edit:
			r.locked = 1
			return
		r.ed["salary_structure"] = "structure"
		if not r.salary_structure or not r.ssa:
			for key in r.v:
				r.ro[key] = "no_structure"
			r.ro["base"] = "no_structure"
			return
		if not r.in_run:
			return
		r.ed["base"] = "base"
		s = structure_doc(r.salary_structure, self.structures)
		struct_rows = {row.salary_component: row for row in s.earnings + s.deductions}
		feeding = {}
		for a in self.run.additional_by_employee.get(r.employee, []):
			feeding.setdefault(a.salary_component, []).append(a)
		r.additional = {k: [a.name for a in v] for k, v in feeding.items()}

		for name, table in self.components.items():
			if table == "employer_contributions":
				continue
			key = f"c:{name}"
			reason = self.readonly_reason(name, struct_rows.get(name), feeding.get(name, []))
			if reason:
				r.ro[key] = reason
			else:
				r.ed[key] = "additional"

	def readonly_reason(self, name, struct_row, docs):
		meta = component_meta(name, {})
		if struct_row is not None:
			if struct_row.statistical_component:
				return "statistical"
			if struct_row.amount_based_on_formula and struct_row.formula:
				return "calculated"
			if struct_row.variable_based_on_taxable_salary:
				return "tax"
		if meta.get("statistical_component"):
			return "statistical"
		if meta.get("variable_based_on_taxable_salary"):
			return "tax"
		if any(d.ref_doctype for d in docs):
			return "linked"
		return None

	def columns(self, rows):
		cols = [
			col("employee", "Staff ID", "fixed", pinned="left"),
			col("employee_name", "Staff Name", "fixed", pinned="left", numeric=False),
			col("salary_structure", "Salary Structure", "fixed", pinned="left", numeric=False),
			col("base", "Base", "input"),
			col("payment_days", "Payment Days", "input"),
			col("working_days", "Working Days", "input"),
		]
		used = []
		for r in rows:
			if r.salary_structure and r.salary_structure not in used:
				used.append(r.salary_structure)

		ordered = {"earnings": [], "deductions": [], "statistical": []}
		for name in used:
			s = structure_doc(name, self.structures)
			for table in ("earnings", "deductions"):
				for row in s.get(table):
					bucket = "statistical" if row.statistical_component else table
					if row.salary_component not in ordered[bucket]:
						ordered[bucket].append(row.salary_component)
		in_structure = set(ordered["earnings"] + ordered["deductions"] + ordered["statistical"])
		present = set()
		for r in rows:
			present.update(k[2:] for k in r.v if k.startswith("c:"))
		for name in sorted(present - in_structure):
			table = self.components.get(name)
			if table in ("earnings", "deductions"):
				ordered[table].append(name)

		cache = {}
		for bucket, group in (
			("earnings", "earning"),
			("deductions", "deduction"),
			("statistical", "statistical"),
		):
			if bucket == "statistical" and not self.settings.show_statistical:
				continue
			for name in ordered[bucket]:
				meta = component_meta(name, cache)
				cols.append(
					col(f"c:{name}", name, group, component=name, abbr=meta.get("salary_component_abbr"))
				)

		if any("loan_repayment" in r.v for r in rows):
			cols.append(col("loan_repayment", "Loan Repayment", "deduction"))
		cols += [
			col("gross_pay", "Gross Pay", "total"),
			col("total_deduction", "Total Deductions", "total"),
		]
		if self.settings.enable_employer_cost:
			for name, table in self.components.items():
				if table == "employer_contributions":
					cols.append(col(f"c:{name}", name, "employer", component=name))
			for row in self.settings.employer_contributions:
				cols.append(col(f"x:{row['label']}", row["label"], "employer"))
			cols.append(col("total_cost", "Total Cost to Company", "employer"))
		if self.previous:
			cols += [
				col("last_net", "Last Net", "variance"),
				col("change", "Change", "variance"),
				col("change_pct", "Change %", "variance"),
			]
		if self.run.slips:
			cols.append(col("email", "Email", "info", numeric=False))
		cols.append(col("net_pay", "Net Pay", "total", pinned="right"))
		return cols


def col(key, label, group, pinned=None, numeric=True, component=None, abbr=None):
	return {
		"key": key,
		"label": label,
		"group": group,
		"pinned": pinned,
		"numeric": numeric,
		"component": component,
		"abbr": abbr,
	}


def email_status(slip):
	if slip.get("email_failed"):
		return "Failed"
	if slip.get("pw_final_sent_on"):
		return "Final sent"
	if slip.get("pw_draft_sent_on"):
		if slip.modified > slip.pw_draft_sent_on:
			return "Changed since draft sent"
		return "Draft sent"
	return "Not sent"


def totals(rows):
	out = {}
	for r in rows:
		if not r.in_run:
			continue
		for k, v in r.v.items():
			if isinstance(v, int | float) and k not in ("change_pct", "payment_days", "working_days"):
				out[k] = flt(out.get(k)) + flt(v)
	return out
