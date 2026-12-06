<template>
	<Dialog v-model:open="open" title="Remittance summary" size="3xl" @after-leave="emit('close')">
		<div class="space-y-3 text-sm">
			<div v-if="!data" class="text-ink-gray-5">Loading...</div>
			<template v-else>
				<p v-if="!data.rows.length" class="text-ink-gray-5">
					No remittance map yet. Fill it in the settings, or use Load Kenya defaults there.
				</p>
				<p v-else-if="!data.employer_cost_on" class="text-ink-gray-5">Employer shares need the employer cost module switched on.</p>
				<table v-if="data.rows.length" class="w-full">
					<thead class="text-left text-xs text-ink-gray-5">
						<tr>
							<th class="py-1">Payee</th>
							<th>Component</th>
							<th class="text-right">Employee share</th>
							<th class="text-right">Employer share</th>
							<th class="text-right">Total</th>
							<th class="pl-4">Due</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="r in data.rows" :key="r.component" class="border-t">
							<td class="py-1">{{ r.payee }}</td>
							<td>{{ r.component }}</td>
							<td class="text-right font-mono">{{ fmt(r.employee_share) }}</td>
							<td class="text-right font-mono">{{ fmt(r.employer_share) }}</td>
							<td class="text-right font-mono">{{ fmt(r.total) }}</td>
							<td class="pl-4">{{ fmtDate(r.due_date) }}</td>
						</tr>
						<tr class="border-t font-semibold">
							<td class="py-1">Total</td>
							<td />
							<td class="text-right font-mono">{{ fmt(sum("employee_share")) }}</td>
							<td class="text-right font-mono">{{ fmt(sum("employer_share")) }}</td>
							<td class="text-right font-mono">{{ fmt(sum("total")) }}</td>
							<td />
						</tr>
					</tbody>
				</table>
				<div v-if="data.reports.length" class="flex flex-wrap gap-2">
					<a v-for="r in data.reports" :key="r.name" :href="r.route" target="_blank" class="text-ink-blue-6 hover:underline">{{ r.name }}</a>
				</div>
			</template>
			<p v-if="error" class="text-ink-red-8">{{ error }}</p>
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Close" @click="open = false" />
				<Button variant="solid" label="Export .xlsx" :disabled="!data?.rows.length" @click="download('exports.remittance_xlsx', { payroll_entry: payrollEntry })" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { Button, Dialog } from "frappe-ui";
import { call, download } from "@/api";
import { fmt, fmtDate } from "@/utils/format";

const props = defineProps({ payrollEntry: String });
const emit = defineEmits(["close"]);
const open = ref(true);
const data = ref(null);
const error = ref("");
const sum = (k) => data.value.rows.reduce((s, r) => s + r[k], 0);

onMounted(async () => {
	data.value = await call("exports.remittance_summary", { payroll_entry: props.payrollEntry }, { get: true }).catch(
		(e) => ((error.value = e.message), null),
	);
});
</script>
