"""Runs the app's tests on a site without leaving anything behind.

bench --site <site> execute payroll_workbook.tests.runner.run [--kwargs "{'module': 'test_parity'}"]

Commits are switched off for the whole run and the transaction is rolled back at the end, so a
development site keeps no test records. CI uses bench run-tests on a throwaway site instead.
"""

import importlib
import io
import sys
import unittest

import frappe

watched = [
	"Company",
	"Employee",
	"Salary Structure",
	"Salary Structure Assignment",
	"Additional Salary",
	"Payroll Entry",
	"Salary Slip",
	"Payroll Workbook Change Log",
	"Payroll Workbook Note",
	"Email Queue",
]
modules = [
	"test_parity",
	"test_edit_rules",
	"test_lifecycle",
	"test_permissions",
	"test_emails",
	"test_modules",
]


def run(module=None, pattern=None, verbosity=2):
	before = {d: frappe.db.count(d) for d in watched}
	commit = frappe.db.commit
	frappe.db.commit = lambda *a, **k: None
	frappe.in_test = True
	frappe.flags.in_test = True
	stream = io.StringIO()
	try:
		suite = unittest.TestSuite()
		for name in [module] if module else modules:
			mod = importlib.import_module(f"payroll_workbook.tests.{name}")
			loaded = unittest.defaultTestLoader.loadTestsFromModule(mod)
			if pattern:
				loaded = unittest.TestSuite(t for s in loaded for t in s if pattern in t.id())
			suite.addTests(loaded)
		result = unittest.TextTestRunner(stream=stream, verbosity=int(verbosity)).run(suite)
	finally:
		frappe.db.rollback()
		frappe.db.commit = commit
		frappe.in_test = False
		frappe.flags.in_test = False
		frappe.clear_cache()
	sys.stdout.write(stream.getvalue())
	after = {d: frappe.db.count(d) for d in watched}
	leaked = {d: after[d] - before[d] for d in watched if after[d] != before[d]}
	print("site unchanged" if not leaked else f"LEFT BEHIND: {leaked}")
	return {"ok": result.wasSuccessful(), "run": result.testsRun}
