// Copyright (c) 2026, Finesoft and contributors
// For license information, please see license.txt

frappe.ui.form.on("Payroll Workbook Settings", {
	load_kenya_defaults(frm) {
		frm.call("load_kenya_defaults").then(({ message }) => {
			frm.dirty();
			frm.refresh_fields();
			let text = __("Added: {0}", [message.added.join(", ") || __("nothing new")]);
			if (message.unclear.length) {
				text += "<br>" + __("Check these by hand, no single match: {0}", [message.unclear.join(", ")]);
			}
			frappe.msgprint({ title: __("Kenya defaults"), message: text });
		});
	},
});
