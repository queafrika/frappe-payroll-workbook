// Copyright (c) 2026, Finesoft and contributors
// For license information, please see license.txt

const pw_open = (name) => {
	window.location.href = `/payroll-workbook/entry/${encodeURIComponent(name)}`;
};

frappe.ui.form.on("Payroll Entry", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("Open Workbook"), () => pw_open(frm.doc.name));
		}
	},
	before_save(frm) {
		frm.__pw_was_new = frm.is_new();
	},
	after_save(frm) {
		if (!frm.__pw_was_new) return;
		frm.__pw_was_new = false;
		frappe
			.xcall("payroll_workbook.api.workbook.desk_settings", { company: frm.doc.company })
			.then((s) => {
				if (s.open_after_create) pw_open(frm.doc.name);
			});
	},
});
