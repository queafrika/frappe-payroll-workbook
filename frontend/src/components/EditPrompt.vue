<template>
	<Dialog v-model:open="open" :title="title" size="xl" @after-leave="emit('close')">
		<div v-if="req" class="space-y-4 text-sm">
			<!-- Base -->
			<template v-if="req.kind === 'base'">
				<div v-if="!req.row.ssa" class="text-ink-gray-7">
					{{ req.row.employee_name }} has no salary structure assignment.
				</div>
				<template v-else>
					<FormControl type="number" label="New Base" v-model="form.value" />
					<p class="text-ink-gray-7">{{ baseMessage }}</p>
				</template>
			</template>

			<!-- Salary structure -->
			<template v-else-if="req.kind === 'structure'">
				<FormControl
					type="select"
					label="Salary structure"
					v-model="form.salary_structure"
					:options="[{ label: 'Pick a structure', value: '' }, ...lookups.structures]"
				/>
				<div class="grid grid-cols-2 gap-3">
					<FormControl type="number" label="Base" v-model="form.base" />
					<FormControl type="date" label="From date" v-model="form.from_date" :description="`No later than ${fmtDate(header.start_date)}`" />
				</div>
				<FormControl
					v-if="lookups.tax_slabs.length"
					type="select"
					label="Income tax slab"
					v-model="form.income_tax_slab"
					:options="[{ label: 'Keep current', value: '' }, ...lookups.tax_slabs]"
				/>
				<p class="text-ink-gray-6">
					A new Salary Structure Assignment is created from the From date. If one already starts that day it is cancelled and amended.
					<span v-if="!req.row.in_run">The employee is added to this run.</span>
				</p>
			</template>

			<!-- Additional Salary -->
			<template v-else-if="req.kind === 'additional'">
				<p v-if="sourceWarning" class="rounded-4 bg-surface-amber-1 p-2 text-ink-amber-6">{{ sourceWarning }}</p>

				<!-- several documents feed this cell -->
				<template v-if="docs.length > 1">
					<p class="text-ink-gray-7">{{ docs.length }} documents add up to {{ fmt(req.previous) }}. Change each one:</p>
					<div v-for="d in multi" :key="d.name" class="grid grid-cols-[1fr_8rem_9rem] items-end gap-2 border-b pb-2">
						<div>
							<div class="font-medium">{{ d.name }}</div>
							<div class="text-xs text-ink-gray-5">
								{{ d.is_recurring ? `Recurring ${fmtDate(d.from_date)} to ${fmtDate(d.to_date)}` : "One-off" }}
							</div>
						</div>
						<FormControl type="number" v-model="d.amount" />
						<FormControl type="select" v-model="d.mode" :options="multiModes(d)" />
					</div>
				</template>

				<template v-else>
					<FormControl type="number" label="New value for the cell" v-model="form.value" @update:modelValue="syncAmount" />

					<template v-if="!doc">
						<div class="flex gap-4">
							<label class="flex items-center gap-2"><input type="radio" value="one_off" v-model="form.mode" /> One-off this period</label>
							<label class="flex items-center gap-2"><input type="radio" value="recurring" v-model="form.mode" /> Recurring</label>
						</div>
						<div v-if="form.mode === 'recurring'" class="grid grid-cols-2 gap-3">
							<FormControl type="date" label="From" v-model="form.from_date" />
							<FormControl type="date" label="To" v-model="form.to_date" />
						</div>
						<label v-if="inStructure" class="flex items-center gap-2">
							<input type="checkbox" v-model="form.overwrite" @change="syncAmount" />
							Overwrite the structure amount ({{ fmt(structurePart) }})
						</label>
					</template>

					<template v-else-if="cleared">
						<p class="text-ink-gray-7">
							{{ doc.is_recurring && !startsThisPeriod ? `End ${doc.name}? Earlier months keep it.` : `Cancel ${doc.name}?` }}
						</p>
					</template>

					<template v-else-if="!doc.is_recurring">
						<p class="text-ink-gray-6">{{ doc.name }} pays {{ fmt(doc.amount) }} this period.</p>
						<div class="flex flex-wrap gap-4">
							<label class="flex items-center gap-2"><input type="radio" value="change" v-model="form.mode" @change="syncAmount" /> Change amount</label>
							<label class="flex items-center gap-2"><input type="radio" value="remove" v-model="form.mode" /> Remove</label>
							<label v-if="!doc.overwrite" class="flex items-center gap-2">
								<input type="radio" value="add_another" v-model="form.mode" @change="syncAmount" /> Add another
							</label>
						</div>
					</template>

					<template v-else>
						<p class="text-ink-gray-6">
							{{ doc.name }} pays {{ fmt(doc.amount) }} every period from {{ fmtDate(doc.from_date) }} to {{ fmtDate(doc.to_date) }}.
						</p>
						<div class="flex flex-wrap gap-4">
							<label class="flex items-center gap-2"><input type="radio" value="from_now" v-model="form.mode" /> Change from this month on</label>
							<label class="flex items-center gap-2"><input type="radio" value="this_month" v-model="form.mode" /> This month only</label>
						</div>
					</template>

					<FormControl
						v-if="!cleared && form.mode !== 'remove'"
						type="number"
						label="Additional Salary amount"
						v-model="form.amount"
						:description="amountHint"
					/>
				</template>
			</template>

			<FormControl type="textarea" label="Note for the change log (optional)" v-model="form.note" />
			<p v-if="error" class="text-ink-red-8">{{ error }}</p>
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Cancel" @click="open = false" />
				<Button v-if="req?.kind === 'base' && !req.row.ssa" variant="solid" label="Assign a structure first" @click="assignInstead" />
				<Button v-else variant="solid" label="Stage" @click="stage" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { Button, Dialog, FormControl } from "frappe-ui";
import { addDays, fmt, fmtDate } from "@/utils/format";

const props = defineProps({
	req: Object,
	header: Object,
	lookups: Object,
	additional: Object,
	columns: Array,
});
const emit = defineEmits(["stage", "close", "assign"]);

const open = ref(false);
const error = ref("");
const form = reactive({});
const multi = ref([]);

const column = computed(() => props.columns.find((c) => c.key === props.req?.key));
const component = computed(() => column.value?.component);
const docs = computed(() => {
	if (!props.req) return [];
	const names = (props.req.row.additional || {})[component.value] || [];
	return names.map((n) => ({ name: n, ...(props.additional[n] || {}) }));
});
const doc = computed(() => (docs.value.length === 1 ? docs.value[0] : null));
const trace = computed(() => props.req?.row.t?.[props.req.key]);
const inStructure = computed(() => trace.value?.k === "fixed" || (trace.value?.k === "additional" && trace.value?.d));
const structurePart = computed(() => {
	if (!props.req) return 0;
	if (!docs.value.length) return Number(props.req.previous || 0);
	const own = docs.value.reduce((s, d) => s + Number(d.amount || 0), 0);
	return doc.value?.overwrite ? 0 : Math.max(0, Number(props.req.previous || 0) - own);
});
const cleared = computed(() => doc.value && Number(form.value) === 0);
const startsThisPeriod = computed(() => doc.value?.from_date >= props.header.start_date);

const title = computed(() => {
	const r = props.req;
	if (!r) return "";
	if (r.kind === "structure") return r.row.salary_structure ? `Change structure, ${r.row.employee_name}` : `Assign a structure, ${r.row.employee_name}`;
	return `${column.value?.label || r.key}, ${r.row.employee_name}`;
});

const baseMessage = computed(() => {
	const r = props.req;
	const v = fmt(form.value);
	if (r.row.ssa_from && r.row.ssa_from >= props.header.start_date) {
		return `${r.row.ssa} will be cancelled and replaced with Base ${v}.`;
	}
	return `A new Salary Structure Assignment from ${fmtDate(props.header.start_date)} with Base ${v} will replace ${r.row.ssa} (Base ${fmt(r.row.base)}). The old one stays for earlier months.`;
});

const sourceWarning = computed(() => {
	const pulled = docs.value.find((d) => d.source && d.source !== "Workbook");
	return pulled ? `${pulled.name} was pulled by ${pulled.source}. The next pull may replace your value.` : "";
});

const amountHint = computed(() => {
	if (form.mode === "add_another") return "The new document adds this on top of the existing one.";
	if (inStructure.value && !form.overwrite && !doc.value) return `Added on top of the structure amount ${fmt(structurePart.value)}.`;
	if (props.req?.row.v?.payment_days < props.req?.row.v?.working_days) return "HRMS may prorate it for payment days.";
	return "";
});

function syncAmount() {
	const value = Number(form.value || 0);
	if (form.mode === "add_another") form.amount = Math.max(0, value - Number(props.req.previous || 0));
	else if (!doc.value && inStructure.value && !form.overwrite) form.amount = Math.max(0, value - structurePart.value);
	else form.amount = Math.max(0, value - structurePart.value * (doc.value && !doc.value.overwrite ? 1 : 0));
}

function multiModes(d) {
	return d.is_recurring
		? [
				{ label: "Keep", value: "keep" },
				{ label: "From this month on", value: "from_now" },
				{ label: "This month only", value: "this_month" },
				{ label: "End it", value: "remove" },
			]
		: [
				{ label: "Keep", value: "keep" },
				{ label: "Change amount", value: "change" },
				{ label: "Remove", value: "remove" },
			];
}

watch(
	() => props.req,
	(r) => {
		if (!r) return;
		error.value = "";
		for (const k of Object.keys(form)) delete form[k];
		Object.assign(form, { value: r.value, note: "" });
		if (r.kind === "structure") {
			Object.assign(form, {
				salary_structure: r.row.salary_structure || "",
				base: r.row.base || 0,
				from_date: props.header.start_date,
				income_tax_slab: "",
			});
		} else if (r.kind === "additional") {
			const d = doc.value;
			Object.assign(form, {
				mode: !d ? "one_off" : d.is_recurring ? "from_now" : "change",
				from_date: props.header.start_date,
				to_date: addDays(addDays(props.header.start_date, 366), -1),
				overwrite: inStructure.value,
			});
			multi.value = docs.value.map((x) => ({ ...x, mode: "keep", amount: x.amount }));
			syncAmount();
		}
		open.value = true;
	},
	{ immediate: true },
);

function base(extra) {
	const r = props.req;
	return { employee: r.row.employee, key: r.key, mods: r.row.mods, note: form.note || undefined, ...extra };
}

function stage() {
	error.value = "";
	const r = props.req;
	const out = [];
	if (r.kind === "base") {
		const v = Number(form.value);
		if (!(v >= 0)) return (error.value = "Enter a Base of zero or more.");
		out.push(base({ kind: "base", value: v, label: `Base ${fmt(r.row.base)} to ${fmt(v)}` }));
	} else if (r.kind === "structure") {
		if (!form.salary_structure) return (error.value = "Pick a structure.");
		if (form.from_date > props.header.start_date) return (error.value = "The From date cannot be after the period start.");
		out.push(
			base({
				kind: "structure",
				salary_structure: form.salary_structure,
				base: Number(form.base || 0),
				from_date: form.from_date,
				income_tax_slab: form.income_tax_slab || undefined,
				label: `Structure ${r.row.salary_structure || "None"} to ${form.salary_structure}, Base ${fmt(form.base)}`,
			}),
		);
	} else if (docs.value.length > 1) {
		for (const d of multi.value) {
			if (d.mode === "keep") continue;
			out.push(
				base({
					kind: "additional",
					component: component.value,
					target: d.name,
					mode: d.mode,
					value: d.mode === "remove" ? 0 : Number(d.amount || 0),
					label: d.mode === "remove" ? `Remove ${d.name}` : `${d.name} to ${fmt(d.amount)}`,
				}),
			);
		}
		if (!out.length) return (error.value = "Nothing changed.");
	} else {
		const amount = Number(form.amount || 0);
		const d = doc.value;
		let mode = form.mode;
		if (cleared.value) mode = "remove";
		if (!d && !amount) return (error.value = "Enter an amount above zero.");
		if (mode === "recurring" && (!form.from_date || !form.to_date || form.to_date < form.from_date)) {
			return (error.value = "Recurring needs a From and a later To date.");
		}
		const labels = {
			one_off: `One-off ${fmt(amount)}`,
			recurring: `Recurring ${fmt(amount)} ${fmtDate(form.from_date)} to ${fmtDate(form.to_date)}`,
			change: `${d?.name} to ${fmt(amount)}`,
			remove: `Remove ${d?.name}`,
			add_another: `Another ${fmt(amount)}`,
			from_now: `${d?.name} to ${fmt(amount)} from this month on`,
			this_month: `${fmt(amount)} this month only`,
		};
		out.push(
			base({
				kind: "additional",
				component: component.value,
				target: d && mode !== "add_another" ? d.name : undefined,
				mode,
				value: mode === "remove" ? 0 : amount,
				overwrite: form.overwrite ? 1 : 0,
				from_date: mode === "recurring" ? form.from_date : undefined,
				to_date: mode === "recurring" ? form.to_date : undefined,
				label: labels[mode],
			}),
		);
		if (mode === "add_another") out[0].key = `${r.key}`;
	}
	emit("stage", out);
	open.value = false;
}

function assignInstead() {
	const r = props.req;
	open.value = false;
	emit("assign", r.row);
}
</script>
