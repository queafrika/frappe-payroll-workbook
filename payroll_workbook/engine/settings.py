import frappe
from frappe.utils import cint, flt

doctype = "Payroll Workbook Settings"


def get_settings(company):
	"""The company's settings, or the field defaults when none were saved."""
	if company and frappe.db.exists(doctype, company):
		doc = frappe.get_cached_doc(doctype, company)
		s = frappe._dict(doc.as_dict())
		s.exists = 1
	else:
		s = frappe._dict(
			company=company, exists=0, required_fields=[], employer_contributions=[], remittance_map=[]
		)
		for df in frappe.get_meta(doctype).fields:
			if (
				df.fieldtype not in ("Table", "Section Break", "Column Break", "Button")
				and df.default is not None
			):
				s[df.fieldname] = df.default
	for f in (
		"open_after_create",
		"show_statistical",
		"enable_employer_cost",
		"enable_change_log",
		"enable_variance",
		"enable_notes",
		"enable_remittance",
		"enable_bank_file",
		"background_threshold",
		"review_window_hours",
	):
		s[f] = cint(s.get(f))
	s.variance_threshold = flt(s.get("variance_threshold"))
	s.max_deduction_share = flt(s.get("max_deduction_share")) or 0.6667
	return s


def public_settings(s):
	keys = [
		"company",
		"exists",
		"open_after_create",
		"background_threshold",
		"show_statistical",
		"enable_employer_cost",
		"enable_change_log",
		"enable_variance",
		"variance_threshold",
		"enable_notes",
		"enable_remittance",
		"enable_bank_file",
		"max_deduction_share",
		"review_window_hours",
		"reply_to",
		"draft_email_template",
		"final_email_template",
		"print_format",
		"password_rule_text",
	]
	return {k: s.get(k) for k in keys}
