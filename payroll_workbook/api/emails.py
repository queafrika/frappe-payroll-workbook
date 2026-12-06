import string

import frappe
from frappe import _
from frappe.utils import cint, cstr, formatdate, get_datetime, getdate, now_datetime

from payroll_workbook.api.lifecycle import set_review_deadline
from payroll_workbook.api.workbook import parse
from payroll_workbook.engine.run import get_stage
from payroll_workbook.engine.settings import get_settings

default_templates = {"draft": "Payslip Draft for Review", "final": "Payslip Final"}
default_print_format = "Payslip (Workbook)"


def employee_values(employee):
	doc = frappe.get_cached_doc("Employee", employee)
	out = {}
	for k, v in doc.as_dict().items():
		if hasattr(v, "strftime"):
			v = getdate(v).strftime("%d%m%Y")
		out[k] = v
	return out


def fill_policy(policy, values):
	"""The password, or None when a field it needs is blank."""
	if not policy:
		return None
	names = [f for _x, f, _y, _z in string.Formatter().parse(policy) if f]
	if not names or any(not cstr(values.get(n)).strip() for n in names):
		return None
	return policy.format(**{n: cstr(values.get(n)).strip() for n in names})


def password_for(employee, settings):
	"""Returns (password, rule text). HRMS's own policy wins when it encrypts slips."""
	ps = frappe.get_cached_doc("Payroll Settings")
	values = employee_values(employee)
	if ps.encrypt_salary_slips_in_emails and ps.password_policy:
		from hrms.payroll.doctype.salary_slip.salary_slip import generate_password_for_pdf

		try:
			return generate_password_for_pdf(ps.password_policy, employee), _("in the format {0}").format(
				ps.password_policy
			)
		except KeyError, IndexError:
			return None, None
	for policy in (settings.password_policy, settings.password_fallback):
		pw = fill_policy(policy, values)
		if pw:
			rule = (
				settings.password_rule_text
				if policy == settings.password_policy
				else _("your date of birth as DDMMYYYY")
			)
			return pw, rule
	return None, None


def slips_for(payroll_entry, employees, mode):
	filters = {"payroll_entry": payroll_entry, "docstatus": 0 if mode == "draft" else 1}
	if employees:
		filters["employee"] = ["in", employees]
	return frappe.get_list(
		"Salary Slip", filters=filters, fields=["name", "employee", "employee_name"], limit_page_length=0
	)


def check_mode(pe, mode):
	stage = get_stage(pe)
	if mode == "draft" and stage != "slips_created":
		frappe.throw(_("Draft payslips can only be sent while the slips are drafts."))
	if mode == "final" and stage not in ("slips_submitted", "paid"):
		frappe.throw(_("Final payslips can only be sent after the slips are submitted."))


def deadline_text(value):
	if not value:
		return ""
	value = get_datetime(value)
	return f"{formatdate(value)} {value.strftime('%H:%M')}"


def render(slip, employee, mode, template, settings, pe, rule):
	t = frappe.get_cached_doc("Email Template", template)
	context = slip.as_dict()
	context.update(
		doc=slip,
		employee=employee,
		mode=mode,
		company=pe.company,
		password_rule=rule,
		start_date=formatdate(slip.start_date),
		end_date=formatdate(slip.end_date),
		review_deadline=deadline_text(pe.get("pw_review_deadline")),
		reply_to=settings.reply_to,
	)
	return frappe.render_template(t.subject, context), frappe.render_template(
		t.response_html if t.use_html else t.response, context
	)


@frappe.whitelist()
def send_dialog(payroll_entry: str, mode: str) -> dict:
	"""Recipients, who will be skipped and why, and the defaults for the dialog."""
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("read")
	settings = get_settings(pe.company)
	slips = slips_for(payroll_entry, None, mode)
	skipped = []
	ready = []
	for s in slips:
		email = frappe.db.get_value("Employee", s.employee, "prefered_email")
		pw, _rule = password_for(s.employee, settings)
		if not email:
			skipped.append(
				{"employee": s.employee, "employee_name": s.employee_name, "reason": _("No email address")}
			)
		elif not pw:
			skipped.append(
				{
					"employee": s.employee,
					"employee_name": s.employee_name,
					"reason": _("Missing the field the password needs"),
				}
			)
		else:
			ready.append(s.employee)
	template = settings.get(f"{mode}_email_template") or default_templates[mode]
	return {
		"template": template if frappe.db.exists("Email Template", template) else None,
		"templates": frappe.get_list("Email Template", pluck="name"),
		"ready": ready,
		"skipped": skipped,
		"review_window_hours": settings.review_window_hours,
		"no_outgoing_account": not frappe.db.exists(
			"Email Account", {"enable_outgoing": 1, "default_outgoing": 1}
		),
		"hrms_emails_on_submit": cint(
			frappe.db.get_single_value("Payroll Settings", "email_salary_slip_to_employee")
		),
	}


@frappe.whitelist()
def preview_email(payroll_entry: str, employee: str, mode: str, template: str) -> dict:
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	pe.check_permission("read")
	settings = get_settings(pe.company)
	slips = slips_for(payroll_entry, [employee], mode)
	if not slips:
		frappe.throw(_("No {0} slip for {1}.").format(mode, employee))
	slip = frappe.get_doc("Salary Slip", slips[0].name)
	_pw, rule = password_for(employee, settings)
	if mode == "draft" and not pe.get("pw_review_deadline"):
		pe.pw_review_deadline = frappe.utils.add_to_date(now_datetime(), hours=settings.review_window_hours)
	subject, body = render(
		slip, frappe.get_cached_doc("Employee", employee), mode, template, settings, pe, rule
	)
	return {"subject": subject, "body": body}


@frappe.whitelist(methods=["POST"])
def send_payslips(
	payroll_entry: str, employees: str | list | None = None, mode: str = "draft", template: str | None = None
) -> dict:
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	frappe.has_permission("Salary Slip", "email", throw=True)
	pe.check_permission("write")
	if mode not in ("draft", "final"):
		frappe.throw(_("Mode must be draft or final."))
	check_mode(pe, mode)
	settings = get_settings(pe.company)
	template = template or settings.get(f"{mode}_email_template") or default_templates[mode]
	if not frappe.db.exists("Email Template", template):
		frappe.throw(_("Pick an email template."))
	employees = parse(employees) or None
	slips = slips_for(payroll_entry, employees, mode)
	if mode == "draft":
		set_review_deadline(payroll_entry, settings.review_window_hours)
	request_id = frappe.generate_hash(length=10)
	frappe.enqueue(
		"payroll_workbook.api.emails.send_job",
		queue="short" if len(slips) < 30 else "long",
		timeout=3000,
		payroll_entry=payroll_entry,
		slips=[s.name for s in slips],
		mode=mode,
		template=template,
		user=frappe.session.user,
		request_id=request_id,
		now=frappe.flags.in_test,
	)
	return {"request_id": request_id, "count": len(slips)}


def send_job(payroll_entry, slips, mode, template, user, request_id):
	frappe.set_user(user)
	pe = frappe.get_doc("Payroll Entry", payroll_entry)
	settings = get_settings(pe.company)
	print_format = settings.print_format or default_print_format
	if not frappe.db.exists("Print Format", print_format):
		print_format = None
	sent, failed, skipped = 0, [], []
	for i, name in enumerate(slips):
		slip = frappe.get_doc("Salary Slip", name)
		employee = frappe.get_cached_doc("Employee", slip.employee)
		email = employee.prefered_email
		pw, rule = password_for(slip.employee, settings)
		if not email or not pw:
			skipped.append(slip.employee)
		else:
			try:
				subject, body = render(slip, employee, mode, template, settings, pe, rule)
				frappe.sendmail(
					recipients=[email],
					subject=subject,
					message=body,
					reply_to=settings.reply_to or None,
					attachments=[
						frappe.attach_print(
							"Salary Slip",
							slip.name,
							file_name=slip.name,
							print_format=print_format,
							password=pw,
							doc=slip,
						)
					],
					reference_doctype="Salary Slip",
					reference_name=slip.name,
				)
				stamp = now_datetime()
				values = {"pw_sent_to": email, "pw_send_count": cint(slip.get("pw_send_count")) + 1}
				values["pw_draft_sent_on" if mode == "draft" else "pw_final_sent_on"] = stamp
				frappe.db.set_value("Salary Slip", slip.name, values, update_modified=False)
				sent += 1
			except Exception as e:
				frappe.log_error(f"Payslip email {slip.name}")
				failed.append({"employee": slip.employee, "error": frappe.utils.strip_html(str(e))[:200]})
		frappe.publish_realtime(
			"payroll_workbook_email",
			{"request_id": request_id, "done": i + 1, "total": len(slips), "sent": sent},
			user=user,
		)
		if not frappe.flags.in_test:
			frappe.db.commit()  # nosemgrep: each sent email is recorded even if a later one fails
	frappe.publish_realtime(
		"payroll_workbook_email",
		{"request_id": request_id, "finished": 1, "sent": sent, "failed": failed, "skipped": skipped},
		user=user,
	)
