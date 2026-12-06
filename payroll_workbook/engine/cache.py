"""Read caches that last for one workbook build; HRMS still does every calculation."""

import contextlib
import copy

import frappe
from frappe.utils import getdate
from hrms.payroll.doctype.salary_slip import salary_slip as slip_module
from hrms.utils.holiday_list import get_holiday_list_ranges_for_employees


@contextlib.contextmanager
def build_cache(pe, employees):
	ranges = {}
	companies = dict(
		frappe.get_all("Employee", {"name": ("in", list(employees))}, ["name", "company"], as_list=True)
	)
	if companies:
		start, end = getdate(pe.start_date), getdate(pe.end_date)
		bulk = get_holiday_list_ranges_for_employees(companies, start, end, raise_exception=False)
		for employee, found in bulk.items():
			if found:
				ranges[(employee, start, end)] = found

	original_ranges = slip_module.get_holiday_list_ranges_for_employee

	def holiday_ranges(employee, start_date, end_date, raise_exception=True):
		key = (employee, getdate(start_date), getdate(end_date))
		if key not in ranges:
			# misses go to HRMS so its own errors still surface
			ranges[key] = original_ranges(employee, start_date, end_date, raise_exception=raise_exception)
		return copy.deepcopy(ranges[key])

	values = {}
	db = frappe.db
	original_get_value = db.get_value

	def get_value(*args, **kwargs):
		if not kwargs.get("cache"):
			return original_get_value(*args, **kwargs)
		key = repr((args, sorted(kwargs.items())))
		if key not in values:
			values[key] = original_get_value(*args, **kwargs)
		return copy.deepcopy(values[key])

	additional = {}
	original_additional = slip_module.get_additional_salaries

	def additional_salaries(employee, start_date, end_date, component_type):
		key = (employee, getdate(start_date), getdate(end_date), component_type)
		if key not in additional:
			additional[key] = original_additional(employee, start_date, end_date, component_type)
		return copy.deepcopy(additional[key])

	slip_module.get_holiday_list_ranges_for_employee = holiday_ranges
	slip_module.get_additional_salaries = additional_salaries
	db.get_value = get_value
	try:
		yield
	finally:
		slip_module.get_holiday_list_ranges_for_employee = original_ranges
		slip_module.get_additional_salaries = original_additional
		if db.__dict__.get("get_value") is get_value:
			del db.get_value
