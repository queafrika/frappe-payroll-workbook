# HRMS v16 facts the workbook relies on

Checked against hrms 16.53.2, frappe 16.56.0, erpnext 16.54.0.

## Salary Slip calculation

- `insert()` runs `before_validate`, `validate`, `before_save`. `validate()` calls `check_existing()` (throws if a slip already exists for the employee and period), then `get_emp_and_working_day_details()`, `set_salary_structure_assignment()` and `calculate_net_pay()`.
- The preview runs the same `before_validate` and `validate` on an unsaved slip with `check_existing` switched off, inside a savepoint that is always rolled back. Nothing is inserted.
- `make_salary_slip(..., for_preview=1)` is not used: with `for_preview` it sets payment days to the calendar days and skips holidays and attendance, so it would not match the slip HRMS creates.
- Structure pick: `check_sal_struct()` takes the latest submitted SSA with `from_date <= end_date` (and the PE's payroll frequency). `set_salary_structure_assignment()` then loads that structure's SSA with `from_date <= actual_start_date` into `slip._salary_structure_assignment` (a dict holding `base`, `variable` and the rest).
- Formulas read `base` from `slip._salary_structure_assignment` (via `get_component_eval_context`). Full-cycle amounts come from `slip._ssa_doc.get_evaluated_components()`, which reads the SSA doc's own `base`. A staged Base must replace both; the preview overrides `set_salary_structure_assignment`, `check_sal_struct` and `_get_ssa_doc` on the slip instance.
- Two SSAs with the same From Date: impossible, `SalaryStructureAssignment.validate_dates` throws `DuplicateAssignment` for a second submitted one.
- Additional Salary rows come from `get_additional_salaries(employee, start, end, component_type)`, imported into the salary_slip module. The preview swaps that module attribute for the length of one employee's preview to add, change or drop staged rows.
- A recurring Additional Salary applies when `from_date <= end_date <= to_date`; a one-off when `payroll_date` is inside the period.
- Statistical components never become slip rows; their values only live in `slip.data` during each pass. The preview snapshots `slip.data` after each `add_structure_components` pass.

## Additional Salary

- `to_date` is not editable after submit; `disabled` is (allow_on_submit). Ending a recurring document means disabling it and creating the replacement. The overlap check ignores disabled documents.
- A submitted Salary Slip links its Additional Salaries, so Frappe's link check refuses to cancel one already used by a submitted slip. The workbook disables such documents instead of cancelling.

## Payroll Entry

- Submitting the Payroll Entry creates the draft slips (`on_submit` calls `create_salary_slips`). Above 30 employees HRMS queues it and publishes `completed_salary_slip_creation`.
- `submit_salary_slips()` queues above 30 slips and publishes `completed_salary_slip_submission`.
- Cancelling a submitted Payroll Entry cancels and deletes every linked slip, cancels the accrual and bank Journal Entries and their Payment Ledger Entries. Above 50 slips the cancel is queued.
- Stage fields: `docstatus`, `salary_slips_created`, `salary_slips_submitted`, and `has_bank_entries()`.

## Emails

- Payroll Settings: `email_salary_slip_to_employee`, `encrypt_salary_slips_in_emails`, `password_policy`, `email_template`, `sender_email`.
- `frappe.attach_print(..., password=...)` encrypts the PDF.
- Employee email used by HRMS: `prefered_email`.

## Speed of the in-memory slip

- Salary Slip validate builds the slip twice: get_emp_and_working_day_details maps the structure with make_salary_slip, which runs calculate_net_pay, and validate then runs calculate_net_pay again. This is HRMS's own cost; at about 22 ms per employee it is most of a workbook build.
- compute_year_to_date, compute_month_to_date and compute_component_wise_year_to_date run at the end of validate, after net pay is final. They only set display fields for the printed slip, so the preview skips them.
- get_holiday_list_ranges_for_employee is called about 8 times per slip and get_additional_salaries 4 times. engine/cache.py fetches holiday ranges for the whole run in one call and memoizes both, plus frappe.db.get_value calls HRMS already marks cache=True, for one build only. Misses fall through to HRMS so its own errors still surface.
- Measured on the dev bench with 100 employees: full build about 2.2 s, one row about 45 ms.
