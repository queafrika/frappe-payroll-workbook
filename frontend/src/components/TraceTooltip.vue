<template>
	<div
		v-if="info"
		class="pointer-events-none fixed z-50 max-w-md rounded-5 border bg-surface-base p-3 text-xs shadow-lg"
		:style="style"
	>
		<div class="mb-1 font-semibold text-ink-gray-9">{{ info.title }}</div>
		<div v-if="info.value !== null" class="mb-2 text-sm text-ink-gray-8">{{ info.value }}</div>

		<template v-if="t && t.k === 'formula' || t && t.k === 'statistical'">
			<div class="font-mono text-ink-gray-7">{{ info.abbr || "value" }} = {{ t.f }}</div>
			<div v-if="t.v && t.v.length" class="mt-1 font-mono text-ink-gray-7">= {{ substituted }}</div>
			<div v-if="t.c" class="mt-1 text-ink-gray-5">Only when: <span class="font-mono">{{ t.c }}</span></div>
		</template>
		<template v-else-if="t && t.k === 'fixed'">
			<div class="text-ink-gray-7">Fixed amount from the salary structure: {{ fmt(t.d) }}</div>
			<div v-if="t.p" class="mt-1 font-mono text-ink-gray-7">
				{{ fmt(t.d) }} x {{ num(t.p[0]) }} / {{ num(t.p[1]) }} = {{ fmt(t.r) }}
			</div>
			<div v-if="t.c" class="mt-1 text-ink-gray-5">Only when: <span class="font-mono">{{ t.c }}</span></div>
		</template>
		<template v-else-if="t && t.k === 'tax'">
			<div class="text-ink-gray-7">Income tax from the tax slab.</div>
			<div v-for="(v, k) in t.x" :key="k" class="flex justify-between gap-4 text-ink-gray-6">
				<span>{{ k.replaceAll("_", " ") }}</span><span>{{ fmt(v) }}</span>
			</div>
		</template>
		<template v-else-if="t && t.k === 'total'">
			<div v-for="[name, v] in t.v" :key="name" class="flex justify-between gap-4 text-ink-gray-6">
				<span>{{ name }}</span><span class="font-mono">{{ fmt(v) }}</span>
			</div>
		</template>
		<template v-else-if="t && t.k === 'days'">
			<div class="text-ink-gray-7">
				Working days {{ num(t.x.working_days) }}, payment days {{ num(t.x.payment_days) }}
			</div>
			<div v-if="t.x.leave_without_pay" class="text-ink-gray-6">Leave without pay {{ num(t.x.leave_without_pay) }}</div>
			<div v-if="t.x.absent_days" class="text-ink-gray-6">Absent {{ num(t.x.absent_days) }}</div>
		</template>
		<template v-else-if="t && t.k === 'base'">
			<div class="text-ink-gray-7">From {{ t.a[0] }}, starting {{ fmtDate(t.x.from_date) }}</div>
		</template>

		<div v-if="docs.length" class="mt-2 border-t pt-2">
			<div v-for="d in docs" :key="d.name" class="text-ink-gray-7">
				<span class="font-medium">{{ d.name }}</span>, {{ fmt(d.amount) }},
				{{ d.is_recurring ? `recurring ${fmtDate(d.from_date)} to ${fmtDate(d.to_date)}` : "one-off" }}
				<span v-if="d.overwrite">, overwrites the structure amount</span>
				<span v-if="d.ref_doctype">, from {{ d.ref_doctype }} {{ d.ref_docname }}</span>
				<span v-if="d.source && d.source !== 'Workbook'">, pulled by {{ d.source }}</span>
			</div>
		</div>
		<div v-if="info.prev !== null" class="mt-2 text-ink-gray-5">Last month: {{ fmt(info.prev) }}</div>
		<div v-if="info.staged" class="mt-2 text-ink-amber-6">Staged: {{ info.staged }}</div>
		<div v-if="info.reason" class="mt-2 text-ink-gray-5">{{ info.reason }}</div>
		<div v-for="n in info.notes" :key="n.name" class="mt-2 rounded-4 bg-surface-blue-1 p-1 text-ink-blue-6">
			{{ n.content }}
		</div>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { fmt, fmtDate, num, readonlyReasons } from "@/utils/format";

const props = defineProps({
	hover: Object,
	columns: Array,
	additional: Object,
	changes: Array,
	notes: Array,
});

const t = computed(() => {
	const h = props.hover;
	if (!h || !h.data || !h.data.t) return null;
	return h.data.t[h.colKey] || null;
});

const column = computed(() => props.columns.find((c) => c.key === props.hover?.colKey));

const docs = computed(() => {
	const h = props.hover;
	if (!h || !h.data || !column.value?.component) return [];
	const names = (h.data.additional || {})[column.value.component] || t.value?.a || [];
	return names.map((n) => ({ name: n, ...(props.additional[n] || {}) })).filter((d) => d.component || d.amount);
});

const info = computed(() => {
	const h = props.hover;
	if (!h || !h.data || h.data.isGroup || h.data.isSubtotal || !column.value) return null;
	const c = column.value;
	if (["employee", "employee_name"].includes(c.key)) {
		return h.data.error ? { title: h.data.employee_name, value: null, reason: h.data.error, prev: null, notes: [] } : null;
	}
	const row = h.data;
	const v = c.key === "salary_structure" ? row.salary_structure || "None" : row.v?.[c.key];
	const reasonKey = row.ro?.[c.key];
	const staged = props.changes.filter((x) => x.employee === row.employee && x.key === c.key).map((x) => x.label);
	let prev = null;
	if (row.prev) {
		if (c.component) prev = row.prev.components?.[c.component] ?? null;
		else if (["net_pay", "gross_pay", "total_deduction"].includes(c.key)) prev = row.prev[c.key];
	}
	return {
		title: `${c.label}, ${row.employee_name}`,
		abbr: c.abbr,
		value: typeof v === "number" ? fmt(v) : v ?? null,
		reason: row.locked ? "Locked: cancel and amend the payroll to change it." : readonlyReasons[reasonKey] || "",
		staged: staged.join("; "),
		prev,
		notes: props.notes.filter((n) => n.employee === row.employee && n.column_key === c.key && !n.resolved),
	};
});

const substituted = computed(() => {
	if (!t.value?.f) return "";
	let text = t.value.f;
	for (const [name, val] of t.value.v || []) {
		const shown = typeof val === "number" ? fmt(val) : String(val);
		text = text.replace(new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "g"), shown);
	}
	return text;
});

const style = computed(() => {
	const e = props.hover?.event;
	if (!e) return {};
	const x = Math.min(e.clientX + 16, window.innerWidth - 460);
	const y = e.clientY + 18 > window.innerHeight - 220 ? e.clientY - 200 : e.clientY + 18;
	return { left: `${x}px`, top: `${y}px` };
});
</script>
