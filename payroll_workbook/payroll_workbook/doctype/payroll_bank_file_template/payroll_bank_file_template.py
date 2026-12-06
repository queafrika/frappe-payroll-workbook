# Copyright (c) 2026, Finesoft and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class PayrollBankFileTemplate(Document):
	def validate(self):
		for row in self.columns:
			if row.source != "Fixed Value" and not row.fieldname:
				frappe.throw(_("Row {0}: pick the field for column {1}.").format(row.idx, row.label))
		if self.file_type == "CSV" and len(self.delimiter or ",") != 1:
			frappe.throw(_("The delimiter must be one character."))
