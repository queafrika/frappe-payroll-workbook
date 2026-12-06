// Copyright (c) 2026, Finesoft and contributors
// For license information, please see license.txt

frappe.ui.form.on("Payroll Workbook Note", {
	refresh(frm) {
		if (frm.doc.payroll_entry) {
			frm.add_custom_button(__("Open Workbook"), () => {
				window.location.href = `/payroll-workbook/entry/${encodeURIComponent(frm.doc.payroll_entry)}`;
			});
		}
	},
});
