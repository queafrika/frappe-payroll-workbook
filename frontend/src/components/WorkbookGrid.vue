<template>
	<div ref="wrap" class="pw-grid h-full w-full" @paste="onPaste">
		<AgGridVue
			class="h-full w-full"
			:theme="theme"
			:rowData="rowData"
			:columnDefs="columnDefs"
			:pinnedBottomRowData="pinnedBottom"
			:getRowId="getRowId"
			:rowClassRules="rowClassRules"
			:defaultColDef="defaultColDef"
			:rowDragManaged="!groupBy"
			:animateRows="false"
			:suppressDragLeaveHidesColumns="true"
			:preventDefaultOnContextMenu="true"
			:stopEditingWhenCellsLoseFocus="true"
			:enterNavigatesVerticallyAfterEdit="true"
			:singleClickEdit="false"
			:rowHeight="30"
			:headerHeight="34"
			@grid-ready="onReady"
			@cell-key-down="onKeyDown"
			@cell-double-clicked="onDoubleClick"
			@cell-mouse-over="(e) => emit('hover', e)"
			@cell-mouse-out="() => emit('hover', null)"
			@cell-context-menu="onContext"
			@row-drag-end="onRowDragEnd"
		/>
	</div>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from "vue";
import { AgGridVue } from "ag-grid-vue3";
import { AllCommunityModule, ModuleRegistry, themeQuartz } from "ag-grid-community";
import { fmt, num, parseNumber } from "@/utils/format";

ModuleRegistry.registerModules([AllCommunityModule]);

const props = defineProps({
	columns: { type: Array, default: () => [] },
	rows: { type: Array, default: () => [] },
	readOnly: Boolean,
	staged: { type: Object, default: () => new Set() },
	noted: { type: Object, default: () => new Set() },
	flagged: { type: Object, default: () => new Set() },
	hiddenGroups: { type: Object, default: () => new Set() },
	groupBy: { type: String, default: "" },
	varianceThreshold: { type: Number, default: 0 },
});
const emit = defineEmits(["edit", "readonly", "structure", "hover", "context", "paste"]);

const wrap = ref(null);
const api = shallowRef(null);
const manualOrder = ref([]);

const theme = themeQuartz.withParams({
	fontSize: 13,
	headerFontSize: 12,
	spacing: 5,
	cellHorizontalPadding: 8,
	headerBackgroundColor: "#f9fafb",
	rowHoverColor: "#f3f4f6",
	selectedRowBackgroundColor: "#eff6ff",
	borderColor: "#e5e7eb",
	wrapperBorderRadius: 0,
	columnBorder: true,
});

const fixedKeys = new Set(["employee", "employee_name", "salary_structure", "email"]);
const widths = { employee: 150, employee_name: 190, salary_structure: 170, email: 150 };

const getRowId = (p) => p.data.id;

function value(row, key) {
	if (!row) return null;
	if (fixedKeys.has(key)) return row[key];
	return row.v ? row.v[key] : null;
}

function editableKind(row, key) {
	if (props.readOnly || !row || row.isGroup || row.isSubtotal || row.locked) return null;
	return row.ed ? row.ed[key] : null;
}

function cellClasses(c) {
	return (p) => {
		const row = p.data;
		const out = [];
		if (c.numeric) out.push("pw-num");
		if (!row || row.isGroup || row.isSubtotal || p.node.rowPinned) return out;
		const kind = editableKind(row, c.key);
		if (kind) out.push("pw-edit");
		else if (c.group !== "fixed" && c.group !== "info") out.push("pw-ro");
		if (c.group === "statistical") out.push("pw-stat");
		if (props.staged.has(`${row.employee}|${c.key}`)) out.push("pw-staged");
		if (props.noted.has(`${row.employee}|${c.key}`)) out.push("pw-noted");
		if (c.key === "net_pay" && Number(value(row, "net_pay")) < 0) out.push("pw-neg");
		if ((c.key === "change" || c.key === "change_pct") && props.varianceThreshold) {
			const pct = Number(row.v?.change_pct);
			if (Number.isFinite(pct) && Math.abs(pct) > props.varianceThreshold) out.push("pw-var");
		}
		if (c.key === "employee" && props.flagged.has(row.employee)) out.push("pw-neg");
		return out;
	};
}

const columnDefs = computed(() =>
	props.columns.map((c) => ({
		colId: c.key,
		headerName: c.label,
		headerTooltip: c.abbr ? `${c.label} (${c.abbr})` : c.label,
		headerClass: `pw-h-${c.group}`,
		pinned: c.pinned || null,
		lockPinned: !!c.pinned,
		hide: props.hiddenGroups.has(c.group),
		width: widths[c.key] || (c.numeric ? 118 : 140),
		rowDrag: c.key === "employee" ? (p) => !props.groupBy && !p.node.rowPinned : false,
		valueGetter: (p) => {
			if (c.key === "salary_structure" && p.data && !p.data.isGroup && !p.data.isSubtotal && !p.node.rowPinned) {
				return p.data.salary_structure || "None";
			}
			return value(p.data, c.key);
		},
		valueFormatter: (p) => {
			if (!c.numeric || fixedKeys.has(c.key)) return p.value ?? "";
			if (c.key === "payment_days" || c.key === "working_days") return num(p.value);
			if (c.key === "change_pct") return p.value === null || p.value === undefined ? "" : `${num(Number(p.value).toFixed(1))}%`;
			return fmt(p.value);
		},
		valueSetter: (p) => {
			const parsed = parseNumber(p.newValue);
			if (parsed === null) return false;
			const edit = { row: p.data, key: c.key, value: parsed, previous: value(p.data, c.key) };
			// after the grid refocuses the cell, or the dialog reads that as focus outside and closes
			setTimeout(() => emit("edit", edit));
			return false;
		},
		editable: (p) => !p.node.rowPinned && editableKind(p.data, c.key) && c.key !== "salary_structure",
		cellEditor: "agTextCellEditor",
		cellClass: cellClasses(c),
		sortable: false,
		suppressHeaderMenuButton: true,
	})),
);

const defaultColDef = { resizable: true, suppressMovable: false };

const visibleRows = computed(() => {
	const order = manualOrder.value;
	if (!order.length || props.groupBy) return props.rows;
	const pos = new Map(order.map((id, i) => [id, i]));
	return [...props.rows].sort((a, b) => (pos.get(a.id) ?? 1e9) - (pos.get(b.id) ?? 1e9));
});

const unsummed = new Set(["change_pct", "payment_days", "working_days"]);

function sums(rows) {
	const out = {};
	for (const r of rows) {
		if (!r.in_run) continue;
		for (const [k, v] of Object.entries(r.v || {})) {
			if (typeof v === "number" && !unsummed.has(k)) out[k] = (out[k] || 0) + v;
		}
	}
	return out;
}

const rowData = computed(() => {
	if (!props.groupBy) return visibleRows.value;
	const groups = new Map();
	for (const r of visibleRows.value) {
		const g = r[props.groupBy] || "Not set";
		if (!groups.has(g)) groups.set(g, []);
		groups.get(g).push(r);
	}
	const out = [];
	for (const [name, list] of [...groups.entries()].sort((a, b) => String(a[0]).localeCompare(String(b[0])))) {
		out.push({ id: `__g:${name}`, isGroup: true, employee: name, employee_name: `${list.length} employees`, v: {} });
		out.push(...list);
		out.push({ id: `__s:${name}`, isSubtotal: true, employee: "", employee_name: `Subtotal ${name}`, v: sums(list) });
	}
	return out;
});

const pinnedBottom = computed(() => [
	{ id: "__total", employee: "", employee_name: "Total", salary_structure: "", v: sums(props.rows) },
]);

// rules are re-checked when row data changes; getRowClass is not
const rowClassRules = {
	"pw-group-head": (p) => !!p.data?.isGroup,
	"pw-subtotal": (p) => !!p.data?.isSubtotal,
	"pw-out-of-run": (p) => p.data?.in_run === 0,
};

function onReady(e) {
	api.value = e.api;
}

const printable = (key) => key.length === 1 || key === "Backspace" || key === "Delete";

function onKeyDown(e) {
	const ev = e.event;
	if (!ev || e.node.rowPinned || !e.data || e.data.isGroup || e.data.isSubtotal) return;
	if (ev.target?.closest?.(".ag-cell-inline-editing")) return;
	const key = e.column.getColId();
	if (key === "salary_structure" && ev.key === "Enter" && editableKind(e.data, key)) {
		setTimeout(() => emit("structure", e.data));
		return;
	}
	if (!editableKind(e.data, key) && (printable(ev.key) || ev.key === "Enter") && !ev.ctrlKey && !ev.metaKey) {
		emit("readonly", { row: e.data, key });
	}
	if ((ev.key === "Delete" || ev.key === "Backspace") && editableKind(e.data, key) && key !== "salary_structure") {
		setTimeout(() => emit("edit", { row: e.data, key, value: 0, previous: value(e.data, key) }));
	}
}

function onDoubleClick(e) {
	if (e.node.rowPinned || !e.data || e.data.isGroup || e.data.isSubtotal) return;
	const key = e.column.getColId();
	if (key === "salary_structure") {
		if (editableKind(e.data, key)) setTimeout(() => emit("structure", e.data));
		else emit("readonly", { row: e.data, key });
	} else if (!editableKind(e.data, key)) {
		emit("readonly", { row: e.data, key });
	}
}

function onContext(e) {
	if (e.node.rowPinned || !e.data || e.data.isGroup || e.data.isSubtotal) return;
	emit("context", { row: e.data, key: e.column.getColId(), event: e.event });
}

function onRowDragEnd() {
	const ids = [];
	api.value.forEachNode((n) => n.data && !n.data.isGroup && !n.data.isSubtotal && ids.push(n.data.id));
	manualOrder.value = ids;
}

function onPaste(ev) {
	if (!api.value || props.readOnly) return;
	const focused = api.value.getFocusedCell();
	if (!focused || focused.rowPinned) return;
	if (document.activeElement && document.activeElement.tagName === "INPUT") return;
	const text = ev.clipboardData?.getData("text/plain");
	if (!text) return;
	ev.preventDefault();
	const lines = text.replace(/\r/g, "").split("\n");
	if (lines.length && lines[lines.length - 1] === "") lines.pop();
	const cols = api.value.getAllDisplayedColumns();
	const startCol = cols.findIndex((c) => c.getColId() === focused.column.getColId());
	const cells = [];
	lines.forEach((line, i) => {
		const node = api.value.getDisplayedRowAtIndex(focused.rowIndex + i);
		if (!node || !node.data || node.data.isGroup || node.data.isSubtotal) return;
		line.split("\t").forEach((text, j) => {
			const col = cols[startCol + j];
			if (!col) return;
			const key = col.getColId();
			const parsed = parseNumber(text);
			cells.push({ row: node.data, key, value: parsed, editable: !!editableKind(node.data, key) });
		});
	});
	emit("paste", cells);
}

function focusEmployee(employee, key) {
	if (!api.value) return;
	const node = api.value.getRowNode(employee);
	if (!node) return;
	api.value.ensureNodeVisible(node, "middle");
	if (key) api.value.ensureColumnVisible(key);
	api.value.setFocusedCell(node.rowIndex, key || "employee");
	api.value.flashCells({ rowNodes: [node] });
}

function displayedOrder() {
	const rows = [];
	api.value?.forEachNodeAfterFilterAndSort((n) => n.data && !n.data.isGroup && !n.data.isSubtotal && rows.push(n.data.id));
	const cols = (api.value?.getAllDisplayedColumns() || []).map((c) => c.getColId());
	return { rows, cols };
}

function refresh() {
	api.value?.refreshCells({ force: true });
}

watch(
	() => [props.staged, props.noted, props.flagged, props.readOnly],
	() => refresh(),
);

defineExpose({ focusEmployee, displayedOrder, refresh, resetOrder: () => (manualOrder.value = []) });
</script>
