<template>
	<div class="mx-auto max-w-4xl p-6">
		<div class="mb-6 flex items-center justify-between">
			<div>
				<h1 class="text-2xl-semibold text-ink-gray-9">Payroll Workbook</h1>
				<p class="text-sm text-ink-gray-5">Each payroll run as one spreadsheet.</p>
			</div>
			<div class="flex gap-2">
				<Button label="Open desk" @click="go('/app/payroll-entry')" />
				<Button variant="solid" label="New payroll" @click="$router.push('/new')" />
			</div>
		</div>
		<div v-if="loading" class="text-sm text-ink-gray-5">Loading...</div>
		<div v-else-if="!runs.length" class="rounded-4 border border-dashed p-8 text-center text-sm text-ink-gray-5">
			No payroll runs yet.
		</div>
		<table v-else class="w-full text-sm">
			<thead>
				<tr class="border-b text-left text-ink-gray-5">
					<th class="py-2">Run</th>
					<th>Company</th>
					<th>Period</th>
					<th>Status</th>
					<th class="text-right">Employees</th>
				</tr>
			</thead>
			<tbody>
				<tr
					v-for="r in runs"
					:key="r.name"
					class="cursor-pointer border-b hover:bg-surface-gray-1"
					@click="$router.push(`/entry/${encodeURIComponent(r.name)}`)"
				>
					<td class="py-2 font-medium">{{ r.name }}</td>
					<td>{{ r.company }}</td>
					<td>{{ fmtDate(r.start_date) }} to {{ fmtDate(r.end_date) }}</td>
					<td>
						<Badge :label="r.status" :theme="theme(r)" />
					</td>
					<td class="text-right">{{ r.number_of_employees }}</td>
				</tr>
			</tbody>
		</table>
	</div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { Badge, Button } from "frappe-ui";
import { call } from "@/api";
import { fmtDate } from "@/utils/format";

const runs = ref([]);
const loading = ref(true);
const go = (url) => (window.location.href = url);
const theme = (r) => ({ 0: "amber", 1: "green", 2: "red" })[r.docstatus] || "gray";

onMounted(async () => {
	runs.value = await call("frappe.client.get_list", {
		doctype: "Payroll Entry",
		fields: ["name", "company", "start_date", "end_date", "status", "docstatus", "number_of_employees"],
		order_by: "start_date desc, creation desc",
		limit_page_length: 50,
	}).finally(() => (loading.value = false));
});
</script>
