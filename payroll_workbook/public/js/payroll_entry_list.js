// Copyright (c) 2026, Finesoft and contributors
// For license information, please see license.txt

frappe.listview_settings["Payroll Entry"] = frappe.listview_settings["Payroll Entry"] || {};
const pw_list_onload = frappe.listview_settings["Payroll Entry"].onload;
frappe.listview_settings["Payroll Entry"].onload = function (listview) {
	if (pw_list_onload) pw_list_onload(listview);
	listview.page.add_inner_button(__("New Payroll (Workbook)"), () => {
		window.location.href = "/payroll-workbook/new";
	});
};
