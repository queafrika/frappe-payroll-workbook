# Copyright (c) 2026, Finesoft and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from payroll_workbook.engine.formula import check_formula

kenya_remittance = [
	("PAYE", "KRA", "PAYE"),
	("NSSF", "NSSF", "NSSF"),
	("SHIF", "SHA", None),
	("AHL", "KRA Housing Levy", "AHL"),
]
kenya_employer = [
	("NSSF", "NSSF Employer", "NSSF"),
	("AHL", "Housing Levy Employer", "GP * 0.015"),
]
kenya_fields = [
	("tax_id", "KRA PIN"),
	("nssf_no", "NSSF No"),
	("shif_no", "SHIF No"),
	("national_id", "National ID"),
]


class PayrollWorkbookSettings(Document):
	def validate(self):
		if not 0 < (self.max_deduction_share or 0) <= 1:
			frappe.throw(_("Maximum deductions share must be between 0 and 1."))
		meta = frappe.get_meta("Employee")
		for row in self.required_fields:
			if not meta.has_field(row.fieldname) and row.fieldname not in ("name", "employee_name"):
				frappe.throw(_("Row {0}: Employee has no field {1}.").format(row.idx, row.fieldname))
			row.label = row.label or meta.get_label(row.fieldname)
		for row in self.employer_contributions:
			check_formula(row.formula)

	@frappe.whitelist()
	def load_kenya_defaults(self) -> dict:
		"""Fills the statutory tables, mapping only components that exist by abbreviation."""
		self.check_permission("write")
		abbrs = component_abbrs(self.company)
		unclear, added = [], []

		have = {r.salary_component for r in self.remittance_map}
		for abbr, payee, employer in kenya_remittance:
			matches = abbrs.get(abbr.lower(), [])
			if len(matches) != 1:
				unclear.append(abbr if not matches else f"{abbr} ({', '.join(matches)})")
				continue
			if matches[0] in have:
				continue
			employer_label = next((e[1] for e in kenya_employer if e[0] == employer), None)
			self.append(
				"remittance_map",
				{
					"salary_component": matches[0],
					"payee": payee,
					"due_day": 9,
					"employer_contribution": employer_label,
				},
			)
			added.append(matches[0])

		labels = {r.label for r in self.employer_contributions}
		for abbr, label, formula in kenya_employer:
			if label in labels or not abbrs.get(abbr.lower()):
				continue
			self.append("employer_contributions", {"label": label, "formula": formula})
			added.append(label)

		meta = frappe.get_meta("Employee")
		fields = {r.fieldname for r in self.required_fields}
		for fieldname, label in kenya_fields:
			fieldname = find_employee_field(meta, fieldname, label)
			if not fieldname:
				unclear.append(label)
			elif fieldname not in fields:
				self.append(
					"required_fields", {"fieldname": fieldname, "label": label, "severity": "Warning"}
				)
				added.append(label)

		return {"added": added, "unclear": unclear}


def component_abbrs(company=None):
	out = {}
	for c in frappe.get_all(
		"Salary Component", fields=["name", "salary_component_abbr"], filters={"disabled": 0}
	):
		if c.salary_component_abbr:
			out.setdefault(c.salary_component_abbr.lower(), []).append(c.name)
	return out


def find_employee_field(meta, fieldname, label):
	if meta.has_field(fieldname):
		return fieldname
	want = label.lower().replace(" ", "")
	for df in meta.fields:
		if (df.label or "").lower().replace(" ", "").replace(".", "") in (want, want + "number"):
			return df.fieldname
	return None
