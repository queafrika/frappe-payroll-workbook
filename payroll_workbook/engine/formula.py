import ast

import frappe
from frappe import _
from frappe.utils import flt
from hrms.payroll.utils import _safe_eval, sanitize_expression

# names that are functions or literals in HRMS formulas, never component values
builtin_names = {
	"True",
	"False",
	"None",
	"int",
	"float",
	"round",
	"min",
	"max",
	"abs",
	"flt",
	"cint",
	"rounded",
}


def variable_names(expression):
	"""Names a formula or condition reads, in the order they first appear."""
	expression = sanitize_expression(expression)
	if not expression:
		return []
	try:
		tree = ast.parse(expression, mode="eval")
	except SyntaxError:
		return []
	seen, called = [], set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
			called.add(node.func.id)
	names = sorted(
		(n for n in ast.walk(tree) if isinstance(n, ast.Name)), key=lambda n: (n.lineno, n.col_offset)
	)
	for node in names:
		if node.id not in seen:
			seen.append(node.id)
	return [n for n in seen if n not in called and n not in builtin_names]


def check_formula(expression):
	expression = sanitize_expression(expression)
	try:
		ast.parse(expression, mode="eval")
	except SyntaxError as e:
		frappe.throw(_("Formula {0} is not valid: {1}").format(frappe.bold(expression), e))


def evaluate(expression, data):
	from hrms.payroll.utils import COMPONENT_EVAL_GLOBALS

	expression = sanitize_expression(expression)
	if not expression:
		return 0
	values = frappe._dict({n: 0 for n in variable_names(expression)})
	values.update(data)
	return flt(_safe_eval(expression, COMPONENT_EVAL_GLOBALS.copy(), values))
