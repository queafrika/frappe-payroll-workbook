import frappe
from frappe import _
from frappe.utils import cint

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + frappe.utils.quote(frappe.request.path)
		raise frappe.Redirect
	if not frappe.has_permission("Payroll Entry", "read"):
		frappe.throw(_("You need read access to Payroll Entry to open the workbook."), frappe.PermissionError)

	conf = frappe.get_conf()
	context.no_cache = 1
	context.boot = {
		"csrf_token": frappe.sessions.get_csrf_token(),
		"user": frappe.session.user,
		"full_name": frappe.utils.get_fullname(frappe.session.user),
		"sitename": frappe.local.site,
		"socketio_port": cint(conf.socketio_port) or 9000,
		"developer_mode": cint(conf.developer_mode),
		"lang": frappe.local.lang,
		"number_format": frappe.db.get_default("number_format") or "#,###.##",
		"date_format": frappe.db.get_default("date_format") or "dd-mm-yyyy",
	}
	frappe.db.commit()  # nosemgrep: the csrf token is created on first visit
	return context
