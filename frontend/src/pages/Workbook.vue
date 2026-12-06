<template>
	<div class="flex h-full flex-col" @keydown.capture="onKeys">
		<!-- header bar -->
		<header class="flex flex-wrap items-center gap-x-6 gap-y-2 border-b px-4 py-2">
			<div class="flex items-center gap-3">
				<button class="text-ink-gray-5 hover:text-ink-gray-8" title="All runs" @click="$router.push('/')">Runs</button>
				<a class="text-lg-semibold text-ink-gray-9 hover:underline" :href="`/app/payroll-entry/${encodeURIComponent(name)}`" target="_blank">{{ name }}</a>
				<Badge v-if="header" :label="header.stage_label" :theme="stageTheme" />
			</div>
			<div v-if="header" class="flex items-center gap-5 text-sm text-ink-gray-6">
				<span>{{ header.company }}</span>
				<span>{{ fmtDate(header.start_date) }} to {{ fmtDate(header.end_date) }}</span>
				<span>{{ inRunCount }} employees</span>
			</div>
			<div v-if="header" class="flex items-center gap-5 text-sm">
				<span><span class="text-ink-gray-5">Gross</span> <b class="font-mono">{{ fmt(totals.gross_pay) }}</b></span>
				<span><span class="text-ink-gray-5">Deductions</span> <b class="font-mono">{{ fmt(totals.total_deduction) }}</b></span>
				<span><span class="text-ink-gray-5">Net</span> <b class="font-mono">{{ fmt(totals.net_pay) }}</b></span>
				<span v-if="header.review_deadline" class="text-ink-gray-5">Review until {{ header.review_deadline.slice(0, 16) }}</span>
			</div>
			<div v-if="header" class="ml-auto flex items-center gap-2">
				<template v-for="a in stageActions" :key="a.label">
					<Button :variant="a.primary ? 'solid' : 'subtle'" :theme="a.danger ? 'red' : 'gray'" :label="a.label" @click="a.run" />
				</template>
				<div class="relative">
					<Button label="More" @click="menuOpen = !menuOpen" />
					<div v-if="menuOpen" class="absolute right-0 z-40 mt-1 w-56 rounded-4 border bg-surface-base py-1 text-sm shadow-lg" @click="menuOpen = false">
						<button v-for="m in moreMenu" :key="m.label" class="block w-full px-3 py-1.5 text-left hover:bg-surface-gray-2" @click="m.run">
							{{ m.label }}
						</button>
					</div>
				</div>
			</div>
		</header>

		<!-- banners -->
		<div v-if="error" class="bg-surface-red-1 px-4 py-2 text-sm text-ink-red-8">{{ error }}</div>
		<template v-if="payload">
			<div v-if="payload.permissions.missing.length" class="bg-surface-amber-1 px-4 py-2 text-sm text-ink-amber-6">
				Read-only. To edit you also need: {{ payload.permissions.missing.map((m) => `${m.doctype} ${m.right}`).join(", ") }}.
			</div>
			<div v-if="lockHeldByOther" class="flex items-center gap-3 bg-surface-amber-1 px-4 py-2 text-sm text-ink-amber-6">
				Being edited by {{ lockInfo.full_name || lockInfo.user }}. You are viewing it read-only.
				<Button size="sm" label="Take over" @click="heartbeat(true)" />
			</div>
			<div v-if="header.stage === 'slips_submitted' || header.stage === 'paid'" class="flex items-center gap-3 bg-surface-gray-2 px-4 py-2 text-sm">
				The slips are submitted, so this payroll is locked. To change pay, cancel it and amend it into a new run.
			</div>
			<div v-if="header.stage === 'cancelled'" class="flex items-center gap-3 bg-surface-red-1 px-4 py-2 text-sm text-ink-red-8">
				This payroll is cancelled.
				<Button v-if="payload.permissions.steps?.amend_run !== false" size="sm" label="Amend into a new run" @click="amendRun" />
			</div>
			<div v-if="header.stage === 'creating' || slipProgress" class="bg-surface-blue-1 px-4 py-2 text-sm text-ink-blue-6">
				{{ slipProgress ? slipProgress.text : "HRMS is creating the salary slips..." }}
			</div>
			<div v-if="payload.pending" class="bg-surface-blue-1 px-4 py-2 text-sm text-ink-blue-6">
				Calculating {{ rowList.length }} of {{ payload.pending.total }} employees...
			</div>
			<div v-if="payload.other_drafts.length" class="bg-surface-amber-1 px-4 py-2 text-sm text-ink-amber-6">
				Another draft run covers the same company, period and filters:
				<a v-for="r in payload.other_drafts" :key="r" class="ml-1 underline" :href="`/payroll-workbook/entry/${r}`">{{ r }}</a>
			</div>
			<div v-if="header.error_message" class="bg-surface-red-1 px-4 py-2 text-sm text-ink-red-8">HRMS reported: {{ stripHtml(header.error_message) }}</div>
		</template>

		<!-- toolbar -->
		<div v-if="payload" class="flex flex-wrap items-center gap-2 border-b px-4 py-1.5 text-sm">
			<input
				ref="search"
				v-model="filters.text"
				class="form-input h-7 w-48 rounded-4 border-outline-gray-2 bg-surface-gray-2 px-2 text-sm"
				placeholder="Search staff (Ctrl+F)"
			/>
			<select v-for="f in selectFilters" :key="f.key" v-model="filters[f.key]" class="form-select h-7 rounded-4 border-outline-gray-2 bg-surface-gray-2 py-0 text-sm">
				<option value="">{{ f.label }}</option>
				<option v-for="o in f.options" :key="o" :value="o">{{ o }}</option>
			</select>
			<label class="flex items-center gap-1"><input type="checkbox" v-model="filters.changed" /> Changed only</label>
			<label class="flex items-center gap-1"><input type="checkbox" v-model="filters.exception" /> Has exception</label>
			<label class="flex items-center gap-1"><input type="checkbox" v-model="filters.staged" /> Has staged edit</label>
			<select v-model="groupBy" class="form-select h-7 rounded-4 border-outline-gray-2 bg-surface-gray-2 py-0 text-sm">
				<option value="">No grouping</option>
				<option value="branch">Group by branch</option>
				<option value="department">Group by department</option>
				<option value="cost_center">Group by cost center</option>
			</select>
			<label v-for="g in hideable" :key="g.key" class="flex items-center gap-1">
				<input type="checkbox" :checked="!hiddenGroups.has(g.key)" @change="toggleGroup(g.key)" /> {{ g.label }}
			</label>
			<div class="ml-auto flex items-center gap-1">
				<Button size="sm" label="Undo" :disabled="!changes.canUndo.value || readOnly" @click="undo" />
				<Button size="sm" label="Redo" :disabled="!changes.canRedo.value || readOnly" @click="redo" />
				<Button size="sm" :label="`Exceptions ${blockingCount ? `(${blockingCount})` : ''}`" :theme="blockingCount ? 'red' : 'gray'" @click="panel = panel === 'exceptions' ? '' : 'exceptions'" />
				<Button v-if="payload.settings.enable_notes" size="sm" label="Notes" @click="panel = panel === 'notes' ? '' : 'notes'" />
				<Button v-if="payload.settings.enable_change_log" size="sm" label="History" @click="panel = panel === 'history' ? '' : 'history'" />
				<Button size="sm" label="Settings" @click="panel = panel === 'settings' ? '' : 'settings'" />
			</div>
		</div>

		<!-- staged bar -->
		<div v-if="changes.count.value" class="flex items-center gap-3 border-b bg-surface-amber-1 px-4 py-1.5 text-sm text-ink-amber-6">
			<b>{{ changes.count.value }} {{ changes.count.value === 1 ? "change" : "changes" }} staged</b>
			<span v-if="previewing">recalculating...</span>
			<Button size="sm" variant="solid" label="Review and apply" @click="reviewOpen = true" />
			<Button size="sm" label="Discard" @click="discard" />
		</div>

		<!-- grid + panel -->
		<div class="flex min-h-0 flex-1">
			<div class="min-w-0 flex-1">
				<div v-if="loading" class="p-6 text-sm text-ink-gray-5">Loading the workbook...</div>
				<div v-else-if="payload && !rowList.length && !payload.pending" class="p-6 text-sm text-ink-gray-6">
					This run has no employees yet.
					<Button v-if="header.stage === 'draft' && canEdit" class="ml-2" label="Get employees" @click="getEmployees" />
				</div>
				<WorkbookGrid
					v-else-if="payload"
					ref="grid"
					:columns="payload.columns"
					:rows="filteredRows"
					:readOnly="readOnly"
					:staged="stagedIndex"
					:noted="notedIndex"
					:flagged="flagged"
					:hiddenGroups="hiddenGroups"
					:groupBy="groupBy"
					:varianceThreshold="payload.settings.variance_threshold || 0"
					@edit="onEdit"
					@structure="(row) => openPrompt({ kind: 'structure', row, key: 'salary_structure' })"
					@readonly="onReadonly"
					@hover="onHover"
					@context="onContext"
					@paste="onPaste"
				/>
			</div>
			<SidePanel
				v-if="panel && payload"
				:tab="panel"
				:payrollEntry="name"
				:company="header.company"
				:stage="header.stage"
				:canEdit="!readOnly"
				:exceptions="exceptions"
				:notes="payload.notes"
				:rows="rowsById"
				:columns="payload.columns"
				:settings="payload.settings"
				@tab="(t) => (panel = t)"
				@close="panel = ''"
				@jump="jump"
				@assign="(e) => openPrompt({ kind: 'structure', row: rowsById[e], key: 'salary_structure' })"
				@exclude="excludeEmployee"
				@reload="load"
			/>
		</div>

		<TraceTooltip
			v-if="payload && hover && !contextMenu"
			:hover="hover"
			:columns="payload.columns"
			:additional="payload.additional"
			:changes="changes.list.value"
			:notes="payload.notes"
		/>

		<div
			v-if="contextMenu"
			class="fixed z-50 w-52 rounded-4 border bg-surface-base py-1 text-sm shadow-lg"
			:style="{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }"
			@mouseleave="contextMenu = null"
		>
			<button v-for="m in contextItems" :key="m.label" class="block w-full px-3 py-1.5 text-left hover:bg-surface-gray-2" @click="m.run(); contextMenu = null">
				{{ m.label }}
			</button>
		</div>

		<EditPrompt
			v-if="prompt"
			:req="prompt"
			:header="header"
			:lookups="payload.lookups"
			:additional="payload.additional"
			:columns="payload.columns"
			@stage="stage"
			@assign="(row) => openPrompt({ kind: 'structure', row, key: 'salary_structure' })"
			@close="prompt = null"
		/>
		<BulkPrompt
			v-if="bulk"
			:cells="bulk.cells"
			:title="bulk.title"
			:columns="payload.columns"
			:additional="payload.additional"
			:header="header"
			@stage="stage"
			@close="bulk = null"
		/>
		<ReviewDialog
			v-if="reviewOpen"
			:payrollEntry="name"
			:changes="changes.list.value"
			:rows="rowsById"
			@remove="removeChange"
			@applied="onApplied"
			@close="reviewOpen = false"
		/>
		<EmailDialog
			v-if="emailMode"
			:payrollEntry="name"
			:mode="emailMode"
			:rows="rowsById"
			:filtered="filteredRows.map((r) => r.employee)"
			@sent="load"
			@close="emailMode = ''"
		/>
		<ConfirmDialog v-if="confirmReq" :req="confirmReq" @close="confirmReq = null" />
		<RemittanceDialog v-if="remittanceOpen" :payrollEntry="name" @close="remittanceOpen = false" />
		<Dialog v-model:open="noteDialog.open" title="Add a note" size="md">
			<div class="space-y-2 text-sm">
				<p class="text-ink-gray-6">{{ noteDialog.label }}</p>
				<FormControl type="textarea" v-model="noteDialog.content" placeholder="e.g. commission confirmed by the BDM" />
			</div>
			<template #actions>
				<div class="flex justify-end gap-2">
					<Button label="Cancel" @click="noteDialog.open = false" />
					<Button variant="solid" label="Save note" @click="saveNote" />
				</div>
			</template>
		</Dialog>
		<input ref="fileInput" type="file" accept=".xlsx,.csv" class="hidden" @change="onImportFile" />
	</div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRouter } from "vue-router";
import { Badge, Button, Dialog, FormControl, toast } from "frappe-ui";
import { call, download, stripHtml } from "@/api";
import { onEvent, subscribeDoc } from "@/socket";
import { changes } from "@/stores/changes";
import { fmt, fmtDate, readonlyReasons } from "@/utils/format";
import WorkbookGrid from "@/components/WorkbookGrid.vue";
import TraceTooltip from "@/components/TraceTooltip.vue";
import EditPrompt from "@/components/EditPrompt.vue";
import BulkPrompt from "@/components/BulkPrompt.vue";
import ReviewDialog from "@/components/ReviewDialog.vue";
import SidePanel from "@/components/SidePanel.vue";
import EmailDialog from "@/components/EmailDialog.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import RemittanceDialog from "@/components/RemittanceDialog.vue";

const props = defineProps({ name: String });
const router = useRouter();

const payload = shallowRef(null);
const rowsById = reactive({});
const order = ref([]);
const exceptions = ref([]);
const loading = ref(true);
const error = ref("");
const previewing = ref(false);
const grid = ref(null);
const search = ref(null);
const fileInput = ref(null);
const panel = ref("");
const prompt = ref(null);
const bulk = ref(null);
const reviewOpen = ref(false);
const emailMode = ref("");
const confirmReq = ref(null);
const remittanceOpen = ref(false);
const menuOpen = ref(false);
const hover = ref(null);
const contextMenu = ref(null);
const groupBy = ref("");
const hiddenGroups = ref(new Set());
const lockInfo = ref(null);
const slipProgress = ref(null);
const noteDialog = reactive({ open: false, content: "", employee: null, key: null, label: "" });
const filters = reactive({ text: "", branch: "", department: "", designation: "", salary_structure: "", changed: false, exception: false, staged: false });

const header = computed(() => payload.value?.header);
const rowList = computed(() => order.value.map((id) => rowsById[id]).filter(Boolean));
const canEdit = computed(() => !!payload.value?.permissions.can_edit);
const lockHeldByOther = computed(() => canEdit.value && lockInfo.value && !lockInfo.value.mine);
const readOnly = computed(() => !canEdit.value || lockHeldByOther.value || header.value?.locked);
const inRunCount = computed(() => rowList.value.filter((r) => r.in_run).length);
const stageTheme = computed(() => ({ draft: "gray", creating: "blue", slips_created: "amber", slips_submitted: "green", paid: "green", cancelled: "red" })[header.value?.stage] || "gray");

const totals = computed(() => {
	const t = { gross_pay: 0, total_deduction: 0, net_pay: 0 };
	for (const r of rowList.value) {
		if (!r.in_run) continue;
		for (const k of Object.keys(t)) t[k] += Number(r.v?.[k] || 0);
	}
	return t;
});

const blockingCount = computed(() => exceptions.value.filter((x) => x.severity === "Blocking").length);
const flagged = computed(() => new Set(exceptions.value.filter((x) => x.severity === "Blocking").map((x) => x.employee)));
const exceptionEmployees = computed(() => new Set(exceptions.value.filter((x) => x.severity !== "Info").map((x) => x.employee)));
const stagedIndex = computed(() => new Set(changes.list.value.map((c) => `${c.employee}|${c.key}`)));
const notedIndex = computed(() => new Set((payload.value?.notes || []).filter((n) => !n.resolved).map((n) => `${n.employee}|${n.column_key}`)));

const distinct = (key) => [...new Set(rowList.value.map((r) => r[key]).filter(Boolean))].sort();
const selectFilters = computed(() => [
	{ key: "branch", label: "All branches", options: distinct("branch") },
	{ key: "department", label: "All departments", options: distinct("department") },
	{ key: "designation", label: "All designations", options: distinct("designation") },
	{ key: "salary_structure", label: "All structures", options: [...distinct("salary_structure"), "None"] },
]);

const hideable = computed(() => {
	const groups = new Set((payload.value?.columns || []).map((c) => c.group));
	return [
		{ key: "statistical", label: "Statistical" },
		{ key: "employer", label: "Employer cost" },
		{ key: "variance", label: "Variance" },
	].filter((g) => groups.has(g.key));
});

function toggleGroup(key) {
	const s = new Set(hiddenGroups.value);
	s.has(key) ? s.delete(key) : s.add(key);
	hiddenGroups.value = s;
}

const filteredRows = computed(() => {
	const text = filters.text.trim().toLowerCase();
	const threshold = payload.value?.settings.variance_threshold || 0;
	return rowList.value.filter((r) => {
		if (text && !`${r.employee} ${r.employee_name}`.toLowerCase().includes(text)) return false;
		for (const k of ["branch", "department", "designation"]) if (filters[k] && r[k] !== filters[k]) return false;
		if (filters.salary_structure && (r.salary_structure || "None") !== filters.salary_structure) return false;
		if (filters.changed && !(Math.abs(Number(r.v?.change_pct)) > threshold)) return false;
		if (filters.exception && !exceptionEmployees.value.has(r.employee)) return false;
		if (filters.staged && !changes.forEmployee(r.employee).length) return false;
		return true;
	});
});

// loading

function setRows(rows, replaceAll = false) {
	if (replaceAll) {
		for (const k of Object.keys(rowsById)) delete rowsById[k];
		order.value = [];
	}
	for (const r of rows) {
		if (!rowsById[r.id]) order.value.push(r.id);
		rowsById[r.id] = r;
	}
}

function mergeColumns(cols) {
	if (!cols?.length || !payload.value) return;
	const have = new Set(payload.value.columns.map((c) => c.key));
	const added = cols.filter((c) => !have.has(c.key));
	if (!added.length) return;
	const list = [...payload.value.columns];
	for (const c of added) {
		const after = list.findLastIndex((x) => x.group === c.group);
		list.splice(after >= 0 ? after + 1 : list.length - 1, 0, c);
	}
	payload.value = { ...payload.value, columns: list };
}

function mergeExceptions(employees, items) {
	const set = new Set(employees);
	exceptions.value = [...exceptions.value.filter((x) => !set.has(x.employee)), ...(items || [])];
}

async function load() {
	loading.value = !payload.value;
	error.value = "";
	try {
		const p = await call("workbook.get_workbook", { payroll_entry: props.name }, { get: true });
		payload.value = p;
		lockInfo.value = p.lock;
		exceptions.value = p.exceptions;
		setRows(p.rows, true);
		const hidden = new Set(hiddenGroups.value);
		if (!p.settings.show_statistical) hidden.add("statistical");
		hiddenGroups.value = hidden;
		if (changes.count.value) refreshRows(changes.employees());
	} catch (e) {
		error.value = e.message;
	} finally {
		loading.value = false;
	}
}

let previewTimer = null;
let pendingEmployees = new Set();
function refreshRows(employees) {
	for (const e of employees) pendingEmployees.add(e);
	clearTimeout(previewTimer);
	previewTimer = setTimeout(async () => {
		const list = [...pendingEmployees];
		pendingEmployees = new Set();
		if (!list.length) return;
		previewing.value = true;
		try {
			const res = await call("workbook.preview_rows", {
				payroll_entry: props.name,
				employees: list,
				staged_changes: changes.list.value.filter((c) => list.includes(c.employee)),
			});
			setRows(res.rows);
			mergeColumns(res.columns);
			mergeExceptions(list, res.exceptions);
			for (const e of res.errors || []) toast.error(`${rowsById[e.employee]?.employee_name || ""} ${e.message}`);
		} catch (e) {
			toast.error(e.message);
		} finally {
			previewing.value = false;
		}
	}, 150);
}

// editing

function openPrompt(req) {
	if (readOnly.value) return;
	hover.value = null;
	prompt.value = { ...req, nonce: Math.random() };
}

function onEdit({ row, key, value, previous }) {
	if (readOnly.value) return;
	if (Number(value) === Number(previous ?? 0) && key !== "base") return;
	const kind = key === "base" ? "base" : row.ed?.[key] === "additional" ? "additional" : null;
	if (!kind) return onReadonly({ row, key });
	openPrompt({ kind, row, key, value, previous });
}

function onReadonly({ row, key }) {
	if (header.value?.locked) return toast.info("This payroll is locked. Cancel and amend it to change pay.");
	if (readOnly.value) return toast.info("Read-only for you right now.");
	const reason = row.ro?.[key];
	if (reason) toast.info(readonlyReasons[reason] || "This cell cannot be edited.");
	else if (["gross_pay", "total_deduction", "net_pay", "payment_days", "working_days"].includes(key)) {
		toast.info("Calculated from Base. Change Base or Additional Salary instead.");
	}
}

function stage(items) {
	const touched = changes.stage(items);
	refreshRows(touched);
}

function undo() {
	refreshRows(changes.undo());
}

function redo() {
	refreshRows(changes.redo());
}

function discard() {
	const touched = changes.employees();
	changes.clear();
	refreshRows(touched);
}

function removeChange(id) {
	refreshRows(changes.remove(id));
}

function onApplied(res) {
	if (res.ok) {
		const touched = changes.employees();
		changes.clear();
		for (const e of res.removed || []) {
			delete rowsById[e];
			order.value = order.value.filter((x) => x !== e);
		}
		setRows(res.rows);
		mergeColumns(res.columns);
		mergeExceptions([...touched, ...(res.removed || [])], res.exceptions);
		toast.success("Changes applied");
		if (res.removed?.length || touched.some((e) => rowsById[e] && !rowsById[e].in_run)) load();
	} else if (res.conflicts?.length) {
		changes.removeEmployees(res.conflicts);
		setRows(res.rows || []);
		toast.error("Someone else changed these employees; their rows were reloaded and your edits for them dropped.");
	}
}

function excludeEmployee(employee) {
	stage([{ kind: "exclude", employee, key: "__run", label: "Remove from this run", mods: rowsById[employee]?.mods }]);
	toast.info("Staged: remove from the run. Review and apply to save.");
}

function onPaste(cells) {
	if (readOnly.value || !cells.length) return;
	bulk.value = { title: "Stage pasted values", cells };
}

// hover, context menu, notes

let hoverTimer = null;
function onHover(e) {
	clearTimeout(hoverTimer);
	if (!e) return (hoverTimer = setTimeout(() => (hover.value = null), 80));
	const colKey = e.column.getColId();
	if (!e.data?.t?.[colKey] && (e.data?.v?.[colKey] ?? null) === null && colKey !== "base") return (hover.value = null);
	const value = { data: e.data, colKey, event: e.event };
	hoverTimer = setTimeout(() => (hover.value = value), hover.value ? 0 : 350);
}

function onContext({ row, key, event }) {
	hover.value = null;
	contextMenu.value = { row, key, x: Math.min(event.clientX, window.innerWidth - 220), y: Math.min(event.clientY, window.innerHeight - 200) };
}

const contextItems = computed(() => {
	const c = contextMenu.value;
	if (!c) return [];
	const col = payload.value.columns.find((x) => x.key === c.key);
	const items = [];
	if (payload.value.settings.enable_notes) {
		items.push({ label: "Add a note", run: () => Object.assign(noteDialog, { open: true, content: "", employee: c.row.employee, key: c.key, label: `${c.row.employee_name}, ${col?.label || c.key}` }) });
	}
	if (!readOnly.value && c.row.ed?.[c.key] === "additional") {
		items.push({ label: "Edit Additional Salary", run: () => openPrompt({ kind: "additional", row: c.row, key: c.key, value: c.row.v?.[c.key] ?? 0, previous: c.row.v?.[c.key] ?? 0 }) });
	}
	if (!readOnly.value && c.row.ed?.salary_structure) {
		items.push({ label: c.row.salary_structure ? "Change structure" : "Assign a structure", run: () => openPrompt({ kind: "structure", row: c.row, key: "salary_structure" }) });
	}
	for (const n of (c.row.additional || {})[col?.component] || []) {
		items.push({ label: `Open ${n}`, run: () => window.open(`/app/additional-salary/${encodeURIComponent(n)}`) });
	}
	if (c.row.slip) items.push({ label: `Open ${c.row.slip}`, run: () => window.open(`/app/salary-slip/${encodeURIComponent(c.row.slip)}`) });
	if (c.row.ssa) items.push({ label: `Open ${c.row.ssa}`, run: () => window.open(`/app/salary-structure-assignment/${encodeURIComponent(c.row.ssa)}`) });
	items.push({ label: "Open employee", run: () => window.open(`/app/employee/${encodeURIComponent(c.row.employee)}`) });
	return items;
});

async function saveNote() {
	if (!noteDialog.content.trim()) return;
	try {
		const doc = await call("notes.add_note", { payroll_entry: props.name, content: noteDialog.content, employee: noteDialog.employee, column_key: noteDialog.key });
		payload.value = { ...payload.value, notes: [doc, ...payload.value.notes] };
		noteDialog.open = false;
	} catch (e) {
		toast.error(e.message);
	}
}

function jump(employee, key) {
	if (!employee) return;
	if (!filteredRows.value.some((r) => r.employee === employee)) {
		Object.assign(filters, { text: "", branch: "", department: "", designation: "", salary_structure: "", changed: false, exception: false, staged: false });
	}
	setTimeout(() => grid.value?.focusEmployee(employee, key), 50);
}

// lifecycle

const hasStaged = () => {
	if (!changes.count.value) return false;
	toast.error("Apply or discard the staged changes first.");
	return true;
};

function totalsLines() {
	return [`${inRunCount.value} employees`, `Gross ${fmt(totals.value.gross_pay)}, deductions ${fmt(totals.value.total_deduction)}, net ${fmt(totals.value.net_pay)}`];
}

function createSlips() {
	if (hasStaged()) return;
	confirmReq.value = {
		title: "Create the salary slips",
		lines: ["Submits the Payroll Entry so HRMS creates a draft slip for every employee in the run.", ...totalsLines()],
		confirm: "Create slips",
		action: async () => {
			const p = await call("lifecycle.create_slips", { payroll_entry: props.name });
			await afterLifecycle(p);
		},
	};
}

function submitSlips() {
	if (hasStaged()) return;
	if (blockingCount.value) {
		panel.value = "exceptions";
		return toast.error(`${blockingCount.value} blocking exceptions must be fixed first.`);
	}
	const deadline = header.value.review_deadline;
	confirmReq.value = {
		title: "Submit the salary slips",
		lines: ["After this the payroll is locked; changes need a cancel and amend.", ...totalsLines()],
		warning: deadline && new Date(deadline.replace(" ", "T")) > new Date() ? `Staff can still report errors until ${deadline.slice(0, 16)}. Submit anyway?` : "",
		confirm: "Submit slips",
		action: async () => {
			const p = await call("lifecycle.submit_slips", { payroll_entry: props.name });
			await afterLifecycle(p);
		},
	};
}

function makeBankEntry() {
	confirmReq.value = {
		title: "Make the bank entry",
		lines: ["HRMS creates a draft bank Journal Entry for the net pay.", ...totalsLines()],
		confirm: "Make bank entry",
		action: async () => {
			const r = await call("lifecycle.make_bank_entry", { payroll_entry: props.name });
			if (r.journal_entry) window.open(`/app/journal-entry/${encodeURIComponent(r.journal_entry)}`);
			await load();
		},
	};
}

async function cancelRun() {
	const info = await call("lifecycle.cancel_preview", { payroll_entry: props.name }, { get: true }).catch((e) => (toast.error(e.message), null));
	if (!info) return;
	confirmReq.value = {
		title: "Cancel this payroll",
		lines: [
			`HRMS will cancel and delete ${info.slips} salary slips (${info.submitted_slips} submitted).`,
			info.journal_entries.length ? `It also cancels these Journal Entries: ${info.journal_entries.join(", ")}.` : "No Journal Entries are linked.",
			"Afterwards you can amend it into a new draft run.",
		],
		warning: info.queued ? "With this many slips HRMS cancels in the background; it can take a few minutes." : "",
		confirm: "Cancel payroll",
		danger: true,
		action: async () => {
			await call("lifecycle.cancel_run", { payroll_entry: props.name });
			await load();
		},
	};
}

async function amendRun() {
	try {
		const name = await call("lifecycle.amend_run", { payroll_entry: props.name });
		router.push(`/entry/${encodeURIComponent(name)}`);
	} catch (e) {
		toast.error(e.message);
	}
}

async function getEmployees() {
	try {
		await call("workbook.get_employees", { payroll_entry: props.name });
		await load();
	} catch (e) {
		toast.error(e.message);
	}
}

let pollTimer = null;
async function afterLifecycle(p) {
	if (p.stage === "creating" || p.status === "Queued") pollProgress();
	await load();
}

function pollProgress() {
	clearInterval(pollTimer);
	pollTimer = setInterval(async () => {
		const p = await call("lifecycle.progress", { payroll_entry: props.name }, { get: true }).catch(() => null);
		if (!p) return;
		const doneSlips = p.draft_slips + p.submitted_slips;
		slipProgress.value = { text: p.status === "Queued" ? `HRMS is working: ${doneSlips} of ${p.employees} slips so far...` : "" };
		if (p.status !== "Queued" && p.stage !== "creating") {
			clearInterval(pollTimer);
			slipProgress.value = null;
			if (p.error_message) toast.error(stripHtml(p.error_message));
			load();
		}
	}, 2500);
}

const stageActions = computed(() => {
	const s = header.value?.stage;
	const out = [];
	if (!canEdit.value || lockHeldByOther.value) return out;
	const may = (step) => payload.value?.permissions.steps?.[step] !== false;
	if (s === "draft" && rowList.value.length && may("create_slips")) out.push({ label: "Create slips", primary: true, run: createSlips });
	if (s === "slips_created") {
		if (may("send_payslips")) out.push({ label: "Send draft payslips", run: () => (emailMode.value = "draft") });
		if (may("submit_slips")) out.push({ label: "Submit slips", primary: true, run: submitSlips });
	}
	if (s === "slips_submitted" && may("make_bank_entry")) out.push({ label: "Make bank entry", primary: true, run: makeBankEntry });
	if ((s === "slips_submitted" || s === "paid") && may("send_payslips")) {
		out.push({ label: "Send final payslips", run: () => (emailMode.value = "final") });
	}
	if (["slips_created", "slips_submitted", "paid"].includes(s) && may("cancel_run")) {
		out.push({ label: "Cancel payroll", danger: true, run: cancelRun });
	}
	return out;
});

const bankTemplates = ref([]);
const moreMenu = computed(() => {
	const items = [
		{ label: "Export view to .xlsx", run: exportXlsx },
		{ label: "Open in desk", run: () => window.open(`/app/payroll-entry/${encodeURIComponent(props.name)}`) },
		{ label: "Reload", run: load },
	];
	if (!readOnly.value) {
		items.unshift({ label: "Import .xlsx or .csv", run: () => fileInput.value.click() });
		items.unshift({ label: "Pull inputs from other apps", run: pullInputs });
	}
	if (payload.value?.settings.enable_remittance) items.push({ label: "Remittance summary", run: () => (remittanceOpen.value = true) });
	if (payload.value?.settings.enable_bank_file && ["slips_submitted", "paid"].includes(header.value?.stage)) {
		for (const t of bankTemplates.value) {
			items.push({ label: `Bank file: ${t.name}`, run: () => download("exports.bank_file", { payroll_entry: props.name, template: t.name }) });
		}
	}
	return items;
});

function exportXlsx() {
	const { rows, cols } = grid.value?.displayedOrder() || {};
	download("exports.export_xlsx", { payroll_entry: props.name, columns: cols, rows, group_by: groupBy.value || undefined });
}

async function pullInputs() {
	try {
		const res = await call("inputs.pull_inputs", { payroll_entry: props.name });
		for (const e of res.errors) toast.error(`${e.source}: ${e.message}`);
		if (!res.sources.length) return toast.info("No app has registered an input source.");
		if (!res.rows.length) return toast.success("Inputs already match.");
		bulk.value = {
			title: "Stage pulled inputs",
			cells: res.rows
				.filter((r) => rowsById[r.employee])
				.map((r) => {
					const row = rowsById[r.employee];
					const key = `c:${r.component}`;
					return {
						row,
						key,
						value: r.after,
						editable: !!row.ed?.[key] || (!row.ro?.[key] && row.in_run && !!row.ssa),
						source: r.source,
						source_ref: r.source_ref,
						fields: r.fields,
						targets: r.targets,
						recurring: r.recurring ? r : null,
						from_date: r.from_date,
						to_date: r.to_date,
					};
				}),
		};
		mergeColumns(res.rows.filter((r) => !payload.value.columns.some((c) => c.key === `c:${r.component}`)).map((r) => ({ key: `c:${r.component}`, label: r.component, group: "earning", numeric: true, component: r.component })));
	} catch (e) {
		toast.error(e.message);
	}
}

function onImportFile(ev) {
	const file = ev.target.files[0];
	ev.target.value = "";
	if (!file) return;
	const reader = new FileReader();
	reader.onload = async () => {
		try {
			const res = await call("inputs.parse_import", { payroll_entry: props.name, filename: file.name, content: reader.result });
			if (res.unknown_columns.length) toast.info(`Ignored columns: ${res.unknown_columns.join(", ")}`);
			if (res.unknown_employees.length) toast.info(`Not in this run: ${res.unknown_employees.join(", ")}`);
			bulk.value = {
				title: "Stage imported values",
				cells: res.cells.filter((c) => rowsById[c.employee]).map((c) => ({ row: rowsById[c.employee], key: c.key, value: c.value, editable: !!rowsById[c.employee].ed?.[c.key] })),
			};
		} catch (e) {
			toast.error(e.message);
		}
	};
	reader.readAsDataURL(file);
}

// keyboard

function onKeys(e) {
	const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName) && !e.target.closest(".ag-root");
	const mod = e.ctrlKey || e.metaKey;
	if (mod && e.key.toLowerCase() === "f") {
		e.preventDefault();
		search.value?.focus();
	} else if (mod && !inInput && e.key.toLowerCase() === "z" && !e.shiftKey && !readOnly.value) {
		e.preventDefault();
		undo();
	} else if (mod && !inInput && (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey)) && !readOnly.value) {
		e.preventDefault();
		redo();
	} else if (e.key === "Escape") {
		contextMenu.value = null;
		menuOpen.value = false;
	}
}

// lock and realtime

let heartbeatTimer = null;
async function heartbeat(force = false) {
	if (!canEdit.value || header.value?.stage === "cancelled") return;
	try {
		lockInfo.value = await call("lock.heartbeat", { payroll_entry: props.name, force: force ? 1 : 0 });
	} catch {
		/* the next beat retries */
	}
}

const offs = [];
function wireRealtime() {
	offs.push(subscribeDoc("Payroll Entry", props.name));
	offs.push(
		onEvent("payroll_workbook_changed", (msg) => {
			if (msg.payroll_entry !== props.name || msg.by === window.user) return;
			toast.info("Another user applied changes; their rows were refreshed.");
			refreshRows(msg.employees);
		}),
	);
	offs.push(
		onEvent("payroll_workbook_lock_taken", (msg) => {
			if (msg.payroll_entry !== props.name) return;
			lockInfo.value = { mine: false, full_name: msg.by };
			toast.info(`${msg.by} took over editing.`);
		}),
	);
	offs.push(
		onEvent("payroll_workbook_rows", (msg) => {
			if (msg.request_id !== payload.value?.pending?.request_id) return;
			if (msg.rows) setRows(msg.rows);
			if (msg.finished) {
				payload.value = { ...payload.value, columns: msg.columns, header: msg.header, pending: null };
				exceptions.value = msg.exceptions;
			}
		}),
	);
	for (const ev of ["completed_salary_slip_creation", "completed_salary_slip_submission"]) {
		offs.push(onEvent(ev, () => load()));
	}
}

function release() {
	if (lockInfo.value?.mine) {
		fetch("/api/method/payroll_workbook.api.lock.release", {
			method: "POST",
			keepalive: true,
			headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": window.csrf_token },
			body: JSON.stringify({ payroll_entry: props.name }),
		}).catch(() => {});
	}
}

function closeMenus(e) {
	if (!e.target.closest(".relative")) menuOpen.value = false;
	if (!e.target.closest(".fixed")) contextMenu.value = null;
}

watch(
	() => props.name,
	() => {
		changes.clear();
		payload.value = null;
		load();
	},
);

watch(
	() => payload.value?.settings.enable_bank_file,
	async (on) => {
		if (on) bankTemplates.value = await call("exports.bank_templates", { payroll_entry: props.name }, { get: true }).catch(() => []);
	},
);

onMounted(async () => {
	changes.clear();
	await load();
	wireRealtime();
	heartbeatTimer = setInterval(heartbeat, 30000);
	window.addEventListener("beforeunload", release);
	document.addEventListener("click", closeMenus);
	if (header.value?.stage === "creating") pollProgress();
});

onUnmounted(() => {
	clearInterval(heartbeatTimer);
	clearInterval(pollTimer);
	offs.forEach((off) => off());
	release();
	window.removeEventListener("beforeunload", release);
	document.removeEventListener("click", closeMenus);
});
</script>
