# Copyright (c) 2026, Finesoft and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class PayrollWorkbookChangeLog(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("The change log cannot be edited."))

	def on_trash(self):
		frappe.throw(_("The change log cannot be deleted."))
