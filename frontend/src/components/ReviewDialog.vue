<template>
	<Dialog v-model:open="open" title="Review and apply" size="3xl" @after-leave="emit('close')">
		<div class="space-y-4 text-sm">
			<div v-if="loading" class="text-ink-gray-5">Working out what Apply will do...</div>
			<template v-else-if="plan">
				<div class="flex flex-wrap gap-2">
					<Badge v-for="s in plan.summary" :key="s.verb + s.doctype" theme="blue" :label="`${s.verb} ${s.count} ${s.doctype}`" />
				</div>
				<div v-if="plan.errors.length" class="rounded-4 bg-surface-red-1 p-2 text-ink-red-8">
					<div v-for="(e, i) in plan.errors" :key="i">{{ nameOf(e.employee) }} {{ e.message }}</div>
				</div>
				<div class="max-h-80 overflow-auto rounded-4 border">
					<table class="w-full">
						<thead class="sticky top-0 bg-surface-gray-1 text-left text-xs text-ink-gray-5">
							<tr>
								<th class="p-2">Employee</th>
								<th class="p-2">What happens</th>
								<th class="p-2 text-right">Net now</th>
								<th class="p-2 text-right">Net after</th>
								<th class="p-2" />
							</tr>
						</thead>
						<tbody>
							<tr v-for="g in groups" :key="g.employee" class="border-t align-top">
								<td class="p-2 font-medium">{{ g.name }}</td>
								<td class="p-2">
									<div v-for="c in g.changes" :key="c.id" class="mb-1">
										<div class="flex items-start gap-2">
											<span class="text-ink-gray-8">{{ c.label }}</span>
											<button class="text-xs text-ink-red-8 hover:underline" @click="removeChange(c.id)">remove</button>
										</div>
										<div v-for="a in actionsFor(c.id)" :key="a.label" class="text-xs text-ink-gray-5">{{ a.label }}</div>
									</div>
									<div v-for="a in rebuilds(g.employee)" :key="a.label" class="text-xs text-ink-gray-5">{{ a.label }}</div>
								</td>
								<td class="p-2 text-right font-mono">{{ fmt(g.net?.old) }}</td>
								<td class="p-2 text-right font-mono" :class="{ 'text-ink-red-8': g.net?.new < 0 }">
									{{ g.net?.error ? g.net.error : fmt(g.net?.new) }}
								</td>
								<td />
							</tr>
						</tbody>
					</table>
				</div>
				<p class="text-ink-gray-5">Everything is applied in one go: all of it succeeds or nothing is saved.</p>
			</template>
			<p v-if="error" class="whitespace-pre-line text-ink-red-8">{{ error }}</p>
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Close" @click="open = false" />
				<Button
					variant="solid"
					label="Apply"
					:loading="applying"
					:disabled="!plan || plan.errors.length > 0 || !changes.length"
					@click="apply"
				/>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import { Badge, Button, Dialog } from "frappe-ui";
import { call } from "@/api";
import { fmt } from "@/utils/format";

const props = defineProps({ payrollEntry: String, changes: Array, rows: Object });
const emit = defineEmits(["close", "remove", "applied"]);

const open = ref(true);
const loading = ref(true);
const applying = ref(false);
const plan = ref(null);
const error = ref("");

const nameOf = (e) => (e && props.rows[e] ? props.rows[e].employee_name : e || "");

const groups = computed(() => {
	const out = new Map();
	for (const c of props.changes) {
		if (!out.has(c.employee)) out.set(c.employee, { employee: c.employee, name: nameOf(c.employee), changes: [] });
		out.get(c.employee).changes.push(c);
	}
	const net = new Map((plan.value?.net || []).map((n) => [n.employee, n]));
	return [...out.values()].map((g) => ({ ...g, net: net.get(g.employee) }));
});

const actionsFor = (id) => (plan.value?.actions || []).filter((a) => a.change === id);
const rebuilds = (employee) =>
	(plan.value?.actions || []).filter((a) => a.type === "slip_rebuild" && a.employee === employee);

async function load() {
	loading.value = true;
	error.value = "";
	try {
		plan.value = await call("workbook.plan_changes", { payroll_entry: props.payrollEntry, changes: props.changes });
	} catch (e) {
		error.value = e.message;
	} finally {
		loading.value = false;
	}
}

function removeChange(id) {
	emit("remove", id);
	setTimeout(() => (props.changes.length ? load() : (open.value = false)));
}

async function apply() {
	applying.value = true;
	error.value = "";
	try {
		const res = await call("actions.apply_changes", { payroll_entry: props.payrollEntry, changes: props.changes });
		emit("applied", res);
		if (res.ok) open.value = false;
		else error.value = (res.errors || []).map((e) => `${nameOf(e.employee)} ${e.message}`).join("\n");
	} catch (e) {
		error.value = e.message;
	} finally {
		applying.value = false;
	}
}

onMounted(load);
</script>
