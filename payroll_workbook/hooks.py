app_name = "payroll_workbook"
app_title = "Payroll Workbook"
app_publisher = "Finesoft"
app_description = "Spreadsheet view of a payroll run for HRMS"
app_email = "admin@queafrika.com"
app_license = "gpl-3.0"

required_apps = ["hrms"]

add_to_apps_screen = [
	{
		"name": "payroll_workbook",
		"logo": "/assets/payroll_workbook/images/logo.svg",
		"title": "Payroll Workbook",
		"route": "/payroll-workbook",
		"has_permission": "payroll_workbook.api.permissions.has_app_permission",
	}
]

website_route_rules = [
	{"from_route": "/payroll-workbook/<path:app_path>", "to_route": "payroll-workbook"},
]

doctype_js = {"Payroll Entry": "public/js/payroll_entry.js"}
doctype_list_js = {"Payroll Entry": "public/js/payroll_entry_list.js"}

after_install = "payroll_workbook.install.after_install"
after_migrate = "payroll_workbook.install.after_migrate"
before_uninstall = "payroll_workbook.install.before_uninstall"

# other apps add their own: payroll_workbook_input_sources = ["app.module.function"]
payroll_workbook_input_sources = []
