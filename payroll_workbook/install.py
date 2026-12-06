import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def custom_fields():
	ro = {"read_only": 1, "no_copy": 1}
	return {
		"Salary Slip": [
			{
				"fieldname": "pw_section",
				"fieldtype": "Section Break",
				"label": "Workbook emails",
				"collapsible": 1,
				"insert_after": "leave_details",
			},
			{
				"fieldname": "pw_draft_sent_on",
				"fieldtype": "Datetime",
				"label": "Draft sent on",
				"insert_after": "pw_section",
				**ro,
			},
			{
				"fieldname": "pw_final_sent_on",
				"fieldtype": "Datetime",
				"label": "Final sent on",
				"insert_after": "pw_draft_sent_on",
				**ro,
			},
			{"fieldname": "pw_column_break", "fieldtype": "Column Break", "insert_after": "pw_final_sent_on"},
			{
				"fieldname": "pw_sent_to",
				"fieldtype": "Data",
				"label": "Sent to",
				"options": "Email",
				"insert_after": "pw_column_break",
				**ro,
			},
			{
				"fieldname": "pw_send_count",
				"fieldtype": "Int",
				"label": "Send count",
				"insert_after": "pw_sent_to",
				**ro,
			},
		],
		"Additional Salary": [
			{
				"fieldname": "pw_source",
				"fieldtype": "Data",
				"label": "Input source",
				"insert_after": "ref_docname",
				"description": "Workbook, or the app that pulled this input",
				**ro,
			},
			{
				"fieldname": "pw_source_ref",
				"fieldtype": "Data",
				"label": "Source reference",
				"insert_after": "pw_source",
				**ro,
			},
		],
		"Payroll Entry": [
			{
				"fieldname": "pw_review_deadline",
				"fieldtype": "Datetime",
				"label": "Payslip review deadline",
				"insert_after": "error_message",
				**ro,
			},
		],
	}


email_templates = {
	"Payslip Draft for Review": {
		"subject": "Draft payslip for review: {{ start_date }} to {{ end_date }}",
		"response": """<p>Dear {{ employee_name }},</p>
<p>Attached is your draft payslip for {{ start_date }} to {{ end_date }}, before salaries are paid.</p>
<p>Please check it. If anything is wrong, reply to this email before {{ review_deadline }}.</p>
<p>The PDF is password protected. The password is {{ password_rule }}.</p>
<p>Regards,<br>{{ company }}</p>""",
	},
	"Payslip Final": {
		"subject": "Payslip: {{ start_date }} to {{ end_date }}",
		"response": """<p>Dear {{ employee_name }},</p>
<p>Attached is your payslip for {{ start_date }} to {{ end_date }}.</p>
<p>The PDF is password protected. The password is {{ password_rule }}.</p>
<p>Regards,<br>{{ company }}</p>""",
	},
}


def after_install():
	setup()


def after_migrate():
	setup()


def setup():
	create_custom_fields(custom_fields(), update=True)
	for name, t in email_templates.items():
		if not frappe.db.exists("Email Template", name):
			frappe.get_doc(
				{
					"doctype": "Email Template",
					"name": name,
					"subject": t["subject"],
					"use_html": 1,
					"response_html": t["response"],
					"response": t["response"],
				}
			).insert(ignore_permissions=True)


def before_uninstall():
	for doctype, fields in custom_fields().items():
		for f in fields:
			name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": f["fieldname"]})
			if name:
				frappe.delete_doc("Custom Field", name, ignore_permissions=True)
	for name in email_templates:
		if frappe.db.exists("Email Template", name):
			frappe.delete_doc("Email Template", name, ignore_permissions=True, force=True)
