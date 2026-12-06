## Payroll Workbook

A spreadsheet view of a payroll run for Frappe HRMS. Each Payroll Entry opens as one grid: a row per employee, a column per salary component, with net pay recalculated as you type.

All figures come from HRMS itself. The workbook builds each salary slip in memory with HRMS's own Salary Slip code and throws it away, so what you see is what HRMS will produce. Nothing is recalculated in the browser.

### What it does

- One row per employee, one column per salary component. Staff ID, Staff Name and Salary Structure stay pinned on the left and Net Pay on the right.
- Base is the only editable pay cell. Formula components are read-only; hover any cell to see how HRMS got the number.
- Editing a variable pay cell creates, amends or cancels the Additional Salary behind it, as a one-off or recurring.
- Assign a salary structure straight from the grid. Employees without one show as None and are flagged.
- Edits are staged first, with undo and redo. Review and apply shows every document that will change and the net pay before and after, then applies everything in one go or nothing at all.
- Exceptions panel: missing structure, negative or zero net, missing statutory numbers, missing bank details, large changes against last month, and more.
- Draft payslips emailed for review before submission, and final payslips after. PDFs are password protected.
- Once slips are submitted the payroll is locked. To change pay, cancel it and amend it into a new run.
- Optional modules, switched on per company in Payroll Workbook Settings: variance against last month, employer cost, remittance summary, bank file templates, change history and cell notes.
- Excel export, import and paste.

### Requirements

- Frappe v16 and HRMS v16.
- Node 18 or later and Yarn, to build the frontend.

### Installation

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch version-16
bench --site $SITE install-app payroll_workbook
bench build --app payroll_workbook
```

`bench build` installs the frontend dependencies and builds the page. Restart the bench workers after installing so they load the new app.

### Using it

Open `/payroll-workbook` on your site, or use Open Workbook on any Payroll Entry. The list view has a New Payroll (Workbook) button.

Access follows standard Frappe roles; the app adds none. To open a run you need read access to Payroll Entry. To edit you need write access to Payroll Entry, plus read access to the salary doctypes; without these the workbook is read-only and lists what is missing.

Each change then needs the rights for what it does, and Review and apply says which ones are missing before anything is saved. Creating a Salary Structure Assignment or Additional Salary needs create and submit. Changing or removing an existing one needs cancel as well, because it is cancelled and a new one created. Run steps (create slips, submit slips, bank entry, cancel) are shown only to users with the matching rights.

With the stock HRMS roles, HR Manager can do everything except change or remove an existing Additional Salary, which needs Additional Salary cancel. Grant it in Role Permissions Manager if your payroll officers should do that.

Only one person edits a run at a time; others see it read-only until the editor leaves or they take over.

### Settings

Payroll Workbook Settings holds one record per company. The Load Kenya defaults button fills in PAYE, NSSF, SHIF and Housing Levy remittances, employer contributions and the required statutory fields, matched by component abbreviation.

### Pulling inputs from other systems

Another app can feed values into the workbook through a hook. The workbook shows what would change, and nothing is saved until the user applies it.

```python
# hooks.py of your app
payroll_workbook_input_sources = ["your_app.payroll.get_inputs"]
```

```python
def get_inputs(payroll_entry):
    return [
        {
            "employee": "HR-EMP-00001",
            "component": "Sales Commission",
            "amount": 12500,
            "recurring": 0,
            "source_ref": "CP-0001",
            "fields": {"your_link_field": "CP-0001"},
        }
    ]
```

`fields` are set on the Additional Salary if it has those fields. An amount of 0 for an employee who already has that component removes it.

### Tests

The tests create their own company, employees and structures. The runner below rolls everything back, so a development site keeps no test records:

```bash
bench --site $SITE execute payroll_workbook.tests.runner.run
bench --site $SITE execute payroll_workbook.tests.runner.run --kwargs "{'module': 'test_parity'}"
```

On a throwaway site you can also use `bench run-tests --app payroll_workbook`.

### Development

```bash
cd apps/payroll_workbook
yarn dev     # Vite dev server for the frontend
yarn build   # production build into payroll_workbook/public/frontend
```

Notes on the HRMS behaviour the workbook relies on are in docs/hrms-v16-notes.md.

### Licence

GNU GPL v3. Third-party packages and their licences are listed in THIRD_PARTY_LICENSES.md.
