# Copyright (c) 2026, Finesoft and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class PayrollWorkbookNote(Document):
	def validate(self):
		if self.has_value_changed("resolved"):
			self.resolved_by = frappe.session.user if self.resolved else None
