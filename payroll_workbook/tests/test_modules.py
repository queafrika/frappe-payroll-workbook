import base64

import frappe

from payroll_workbook.api import exports, inputs, lifecycle
from payroll_workbook.api.workbook import get_workbook
from payroll_workbook.tests import fixtures
from payroll_workbook.tests.utils import PayrollTestCase


def settings(**kw):
	if frappe.db.exists("Payroll Workbook Settings", fixtures.company):
		doc = frappe.get_doc("Payroll Workbook Settings", fixtures.company)
	else:
		doc = frappe.new_doc("Payroll Workbook Settings")
		doc.company = fixtures.company
	doc.update(kw)
	doc.save()
	frappe.clear_document_cache("Payroll Workbook Settings", fixtures.company)
	return doc


class TestModules(PayrollTestCase):
	def test_kenya_preset_maps_by_abbreviation(self):
		doc = settings()
		res = doc.load_kenya_defaults()
		doc.save()
		ab = fixtures.actual_abbrs()
		comps = {r.salary_component for r in doc.remittance_map}
		for code in ("PAYE", "NSSF", "SHIF", "AHL"):
			unique = frappe.db.count("Salary Component", {"salary_component_abbr": code}) == 1
			if ab[code] == code and unique:
				self.assertIn(f"PW {code}", comps)
			else:
				self.assertTrue(any(code in u for u in res["unclear"]), code)

	def test_employer_cost_and_remittance(self):
		doc = settings(enable_employer_cost=1, enable_remittance=1)
		doc.load_kenya_defaults()
		doc.save()
		frappe.clear_document_cache("Payroll Workbook Settings", fixtures.company)
		pe = self.make_run()
		wb = get_workbook(pe.name)
		self.assertIn("total_cost", [c["key"] for c in wb["columns"]])
		row = next(r for r in wb["rows"] if r.employee == self.e(9))
		ab = fixtures.actual_abbrs()
		if ab["NSSF"] == "NSSF" and ab["GP"] == "GP":
			self.assertEqual(row.v["x:NSSF Employer"], 6480)
			self.assertAlmostEqual(
				row.v["x:Housing Levy Employer"], row.v["c:PW Gross Pay"] * 0.015, places=2
			)
		self.assertAlmostEqual(
			row.v["total_cost"],
			row.v["gross_pay"] + row.v["x:NSSF Employer"] + row.v["x:Housing Levy Employer"],
			places=2,
		)
		rem = {r["component"]: r for r in exports.remittance_summary(pe.name)["rows"]}
		if "PW NSSF" not in rem:
			return
		total_nssf = sum(r.v.get("c:PW NSSF", 0) for r in wb["rows"] if r.in_run)
		self.assertAlmostEqual(rem["PW NSSF"]["employee_share"], total_nssf, places=2)
		self.assertAlmostEqual(rem["PW NSSF"]["employer_share"], total_nssf, places=2)
		self.assertEqual(rem["PW PAYE"]["due_date"], "2027-01-09")

	def test_export_xlsx(self):
		pe = self.make_run()
		exports.export_xlsx(pe.name, ["employee", "employee_name", "net_pay"], None, "branch")
		self.assertEqual(frappe.response["type"], "binary")
		self.assertTrue(frappe.response["filecontent"])

	def test_bank_file(self):
		pe = self.make_run()
		frappe.get_doc(
			{
				"doctype": "Payroll Bank File Template",
				"template_name": "PW Test Bank",
				"company": fixtures.company,
				"file_type": "CSV",
				"columns": [
					{"label": "Account", "source": "Employee Field", "fieldname": "bank_ac_no"},
					{"label": "Name", "source": "Employee Field", "fieldname": "employee_name"},
					{"label": "Amount", "source": "Salary Slip Field", "fieldname": "net_pay"},
					{"label": "Ref", "source": "Fixed Value", "value": "SALARY"},
				],
			}
		).insert()
		self.assertRaises(frappe.ValidationError, exports.bank_file, pe.name, "PW Test Bank")
		from payroll_workbook.api.notes import acknowledge

		acknowledge(pe.name, f"no_structure:{self.e(20)}:salary_structure", "x", "Exclusion")
		lifecycle.create_slips(pe.name)
		lifecycle.submit_slips(pe.name)
		exports.bank_file(pe.name, "PW Test Bank")
		lines = frappe.response["filecontent"].strip().splitlines()
		self.assertEqual(lines[0].strip(), "Account,Name,Amount,Ref")
		self.assertEqual(len(lines), 20)
		self.assertTrue(lines[1].strip().endswith(",SALARY"))

	def test_variance_against_last_month(self):
		nov = self.make_run(start_date="2026-11-01", end_date="2026-11-30", posting_date="2026-11-30")
		from payroll_workbook.api.notes import acknowledge

		acknowledge(nov.name, f"no_structure:{self.e(20)}:salary_structure", "x", "Exclusion")
		frappe.db.set_value("Employee", self.e(13), "status", "Active")
		lifecycle.create_slips(nov.name)
		lifecycle.submit_slips(nov.name)
		pe = self.make_run()
		wb = get_workbook(pe.name)
		self.assertEqual(wb["previous"]["payroll_entry"], nov.name)
		row = next(r for r in wb["rows"] if r.employee == self.e(1))
		self.assertAlmostEqual(row.v["change"], 15000 * 0.7, delta=5000)
		self.assertIn("variance", {x["code"] for x in wb["exceptions"]})

	def test_import_parse(self):
		pe = self.make_run()
		csv = f"Staff ID,Base,PW Commission,COM,Nonsense\n{self.e(10)},61000,500,,x\nNOPE,1,1,,\n"
		res = inputs.parse_import(pe.name, "pay.csv", base64.b64encode(csv.encode()).decode())
		self.assertIn({"employee": self.e(10), "key": "base", "value": 61000}, res["cells"])
		self.assertIn({"employee": self.e(10), "key": "c:PW Commission", "value": 500}, res["cells"])
		self.assertEqual(res["unknown_columns"], ["Nonsense"])
		self.assertEqual(res["unknown_employees"], ["NOPE"])

	def test_input_sources(self):
		pe = self.make_run()
		frappe.flags.pw_test_inputs = [
			{"employee": self.e(1), "component": "PW Commission", "amount": 15000},
			{"employee": self.e(2), "component": "PW Commission", "amount": 9000, "source_ref": "CP-1"},
		]
		from unittest.mock import patch

		real = frappe.get_hooks

		def hooks(name=None, *a, **k):
			if name == "payroll_workbook_input_sources":
				return ["payroll_workbook.tests.test_modules.fake_source"]
			return real(name, *a, **k)

		with patch("frappe.get_hooks", side_effect=hooks):
			res = inputs.pull_inputs(pe.name)
		self.assertEqual(len(res["rows"]), 1)
		self.assertEqual(res["rows"][0]["before"], 8000)
		self.assertEqual(res["rows"][0]["after"], 9000)
		self.assertEqual(res["rows"][0]["targets"], [self.emp[2]["commission"]])


def fake_source(pe):
	return frappe.flags.pw_test_inputs
