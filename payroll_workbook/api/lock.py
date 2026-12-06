"""Soft edit lock per Payroll Entry: one editor at a time, held by a 60-second heartbeat."""

import time

import frappe
from frappe import _

ttl = 60


def key(payroll_entry):
	return f"payroll_workbook:lock:{payroll_entry}"


def holder(payroll_entry):
	value = frappe.cache.get_value(key(payroll_entry))
	if value and time.time() - value.get("at", 0) < ttl:
		return value
	return None


def take(payroll_entry, force=False):
	"""Takes or refreshes the lock; returns who holds it afterwards."""
	current = holder(payroll_entry)
	user = frappe.session.user
	if current and current["user"] != user and not force:
		return current
	value = {"user": user, "at": time.time(), "full_name": frappe.utils.get_fullname(user)}
	frappe.cache.set_value(key(payroll_entry), value, expires_in_sec=ttl)
	if current and current["user"] != user:
		frappe.publish_realtime(
			"payroll_workbook_lock_taken",
			{"payroll_entry": payroll_entry, "by": value["full_name"]},
			user=current["user"],
		)
	return value


def require(payroll_entry):
	current = holder(payroll_entry)
	if current and current["user"] != frappe.session.user:
		frappe.throw(_("{0} is editing this payroll.").format(current.get("full_name") or current["user"]))


@frappe.whitelist(methods=["POST"])
def heartbeat(payroll_entry: str, force: bool = False) -> dict:
	frappe.has_permission("Payroll Entry", "write", payroll_entry, throw=True)
	value = take(payroll_entry, force=frappe.utils.cint(force))
	return {
		"mine": value["user"] == frappe.session.user,
		"user": value["user"],
		"full_name": value.get("full_name"),
	}


@frappe.whitelist(methods=["POST"])
def release(payroll_entry: str) -> None:
	current = holder(payroll_entry)
	if current and current["user"] == frappe.session.user:
		frappe.cache.delete_value(key(payroll_entry))
