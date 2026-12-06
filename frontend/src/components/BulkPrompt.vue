<template>
	<Dialog v-model:open="open" :title="title" size="3xl" @after-leave="emit('close')">
		<div class="space-y-4 text-sm">
			<div v-if="hasNew" class="space-y-2 rounded-4 border p-3">
				<div class="font-medium">Cells with no Additional Salary yet</div>
				<div class="flex gap-4">
					<label class="flex items-center gap-2"><input type="radio" value="one_off" v-model="choice.newMode" /> One-off this period</label>
					<label class="flex items-center gap-2"><input type="radio" value="recurring" v-model="choice.newMode" /> Recurring</label>
				</div>
				<div v-if="choice.newMode === 'recurring'" class="grid grid-cols-2 gap-3">
					<FormControl type="date" label="From" v-model="choice.from_date" />
					<FormControl type="date" label="To" v-model="choice.to_date" />
				</div>
				<label class="flex items-center gap-2"><input type="checkbox" v-model="choice.overwrite" /> Overwrite the structure amount where the structure has the component</label>
			</div>
			<div v-if="hasRecurring" class="space-y-2 rounded-4 border p-3">
				<div class="font-medium">Cells fed by a recurring Additional Salary</div>
				<div class="flex gap-4">
					<label class="flex items-center gap-2"><input type="radio" value="from_now" v-model="choice.recurringMode" /> Change from this month on</label>
					<label class="flex items-center gap-2"><input type="radio" value="this_month" v-model="choice.recurringMode" /> This month only</label>
				</div>
			</div>
			<div class="max-h-72 overflow-auto rounded-4 border">
				<table class="w-full">
					<thead class="sticky top-0 bg-surface-gray-1 text-left text-xs text-ink-gray-5">
						<tr>
							<th class="p-2"><input type="checkbox" :checked="allOn" @change="toggleAll" /></th>
							<th class="p-2">Employee</th>
							<th class="p-2">Column</th>
							<th class="p-2 text-right">Now</th>
							<th class="p-2 text-right">New</th>
							<th class="p-2">Action</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="item in items" :key="item.id" class="border-t" :class="{ 'text-ink-gray-4': item.skip }">
							<td class="p-2"><input type="checkbox" v-model="item.on" :disabled="!!item.skip" /></td>
							<td class="p-2">{{ item.row.employee_name }}</td>
							<td class="p-2">{{ item.label }}</td>
							<td class="p-2 text-right font-mono">{{ fmt(item.previous) }}</td>
							<td class="p-2 text-right font-mono">{{ fmt(item.value) }}</td>
							<td class="p-2 text-xs">{{ item.skip || describe(item) }}</td>
						</tr>
					</tbody>
				</table>
			</div>
			<FormControl type="textarea" label="Note for the change log (optional)" v-model="choice.note" />
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Cancel" @click="open = false" />
				<Button variant="solid" :label="`Stage ${selected.length}`" :disabled="!selected.length" @click="stage" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import { Button, Dialog, FormControl } from "frappe-ui";
import { addDays, fmt, readonlyReasons } from "@/utils/format";

const props = defineProps({
	cells: Array,
	columns: Array,
	additional: Object,
	header: Object,
	title: { type: String, default: "Stage pasted values" },
});
const emit = defineEmits(["stage", "close"]);

const open = ref(true);
const choice = reactive({
	newMode: "one_off",
	recurringMode: "from_now",
	overwrite: true,
	from_date: props.header.start_date,
	to_date: addDays(addDays(props.header.start_date, 366), -1),
	note: "",
});

const colByKey = Object.fromEntries(props.columns.map((c) => [c.key, c]));

function docsFor(row, component) {
	return ((row.additional || {})[component] || []).map((n) => ({ name: n, ...(props.additional[n] || {}) }));
}

const items = ref(
	props.cells
		.map((cell, i) => {
			const c = colByKey[cell.key];
			const previous = cell.key === "base" ? cell.row.base : cell.row.v?.[cell.key];
			const item = { ...cell, id: i, label: c?.label || cell.key, previous, on: true, skip: "" };
			if (!c) item.skip = "Unknown column";
			else if (cell.value === null || cell.value === undefined) item.skip = "Not a number";
			else if (!cell.editable) item.skip = readonlyReasons[cell.row.ro?.[cell.key]] || "Not editable";
			else if (Number(previous || 0) === Number(cell.value) && !cell.source) item.skip = "No change";
			if (!item.skip && c.component) {
				item.component = c.component;
				item.docs = cell.targets ? cell.targets.map((n) => ({ name: n, ...(props.additional[n] || {}) })) : docsFor(cell.row, c.component);
				if (item.docs.length > 1) item.skip = "Several documents; edit the cell itself";
				const t = cell.row.t?.[cell.key];
				item.inStructure = t?.k === "fixed";
				if (cell.recurring && !item.docs.length) item.forceRecurring = cell;
			}
			if (item.skip) item.on = false;
			return item;
		})
		.filter((i) => i.skip !== "No change" || props.cells.length < 50),
);

const selected = computed(() => items.value.filter((i) => i.on && !i.skip));
const allOn = computed(() => items.value.filter((i) => !i.skip).every((i) => i.on));
const hasNew = computed(() => selected.value.some((i) => i.component && !i.docs.length && !i.forceRecurring));
const hasRecurring = computed(() => selected.value.some((i) => i.docs?.[0]?.is_recurring));

function toggleAll() {
	const on = !allOn.value;
	for (const i of items.value) if (!i.skip) i.on = on;
}

function modeOf(i) {
	if (i.key === "base") return "base";
	const d = i.docs[0];
	if (!d) return i.forceRecurring ? "recurring" : choice.newMode;
	if (Number(i.value) === 0) return "remove";
	return d.is_recurring ? choice.recurringMode : "change";
}

function describe(i) {
	const m = modeOf(i);
	return {
		base: "New Base",
		one_off: "New one-off",
		recurring: "New recurring",
		change: `Amend ${i.docs?.[0]?.name}`,
		remove: `Remove ${i.docs?.[0]?.name}`,
		from_now: `${i.docs?.[0]?.name} from this month on`,
		this_month: `${i.docs?.[0]?.name} this month only`,
	}[m];
}

function stage() {
	const out = [];
	for (const i of selected.value) {
		const mode = modeOf(i);
		const base = { employee: i.row.employee, key: i.key, mods: i.row.mods, note: choice.note || undefined };
		if (mode === "base") {
			out.push({ ...base, kind: "base", value: i.value, label: `Base ${fmt(i.previous)} to ${fmt(i.value)}` });
			continue;
		}
		const d = i.docs[0];
		const overwrite = i.inStructure && !d ? (choice.overwrite ? 1 : 0) : 0;
		let amount = Number(i.value);
		if (i.inStructure && !d && !overwrite) amount = Math.max(0, amount - Number(i.previous || 0));
		const recurring = i.forceRecurring;
		out.push({
			...base,
			kind: "additional",
			component: i.component,
			target: d?.name,
			mode,
			value: mode === "remove" ? 0 : amount,
			overwrite,
			from_date: mode === "recurring" ? recurring?.from_date || choice.from_date : undefined,
			to_date: mode === "recurring" ? recurring?.to_date || choice.to_date : undefined,
			source: i.source,
			source_ref: i.source_ref,
			fields: i.fields,
			label: `${describe(i)}, ${fmt(i.value)}`,
		});
	}
	emit("stage", out);
	open.value = false;
}
</script>
