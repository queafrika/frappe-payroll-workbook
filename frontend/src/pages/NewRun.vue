<template>
	<div class="mx-auto max-w-2xl p-6">
		<button class="mb-4 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="$router.push('/')">
			Back to runs
		</button>
		<h1 class="mb-1 text-2xl-semibold">New payroll run</h1>
		<p class="mb-6 text-sm text-ink-gray-5">
			Creates the Payroll Entry, gets its employees and opens the workbook.
		</p>
		<div v-if="!form.company && loaded" class="text-sm text-ink-red-8">You cannot see any company.</div>
		<div class="grid grid-cols-2 gap-4">
			<FormControl type="select" label="Company" v-model="form.company" :options="companies" @change="loadDefaults" />
			<FormControl type="date" label="Posting date" v-model="form.posting_date" />
			<FormControl
				type="select"
				label="Frequency"
				v-model="form.payroll_frequency"
				:options="['Monthly', 'Fortnightly', 'Bimonthly', 'Weekly', 'Daily']"
				@change="periodChanged"
			/>
			<div />
			<FormControl type="date" label="Start date" v-model="form.start_date" @change="periodChanged" />
			<FormControl type="date" label="End date" v-model="form.end_date" />
			<LinkInput label="Branch (optional)" doctype="Branch" v-model="form.branch" />
			<LinkInput label="Department (optional)" doctype="Department" v-model="form.department" />
			<LinkInput label="Designation (optional)" doctype="Designation" v-model="form.designation" />
			<div />
			<LinkInput
				label="Payroll payable account"
				doctype="Account"
				v-model="form.payroll_payable_account"
				:filters="{ company: form.company, is_group: 0, account_type: 'Payable' }"
			/>
			<LinkInput
				label="Payment account"
				doctype="Account"
				v-model="form.payment_account"
				:filters="{ company: form.company, is_group: 0, account_type: ['in', ['Bank', 'Cash']] }"
			/>
		</div>
		<div v-if="openRuns.length" class="mt-4 rounded-4 bg-surface-amber-1 p-3 text-sm text-ink-amber-6">
			Another draft run exists for this company, period and filters:
			<a v-for="r in openRuns" :key="r" class="ml-1 underline" :href="`/payroll-workbook/entry/${r}`">{{ r }}</a>
		</div>
		<div v-if="error" class="mt-4 whitespace-pre-line text-sm text-ink-red-8">{{ error }}</div>
		<div class="mt-6 flex justify-end">
			<Button variant="solid" :loading="saving" label="Create and open workbook" @click="create" />
		</div>
	</div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { Button, FormControl } from "frappe-ui";
import { call } from "@/api";
import LinkInput from "@/components/LinkInput.vue";

const router = useRouter();
const form = reactive({ payroll_frequency: "Monthly" });
const companies = ref([]);
const openRuns = ref([]);
const error = ref("");
const saving = ref(false);
const loaded = ref(false);

async function loadDefaults() {
	const d = await call("workbook.new_run_defaults", { company: form.company });
	companies.value = d.companies;
	Object.assign(form, {
		company: d.company,
		currency: d.currency,
		posting_date: form.posting_date || d.posting_date,
		start_date: d.start_date,
		end_date: d.end_date,
		payroll_payable_account: d.payroll_payable_account,
		payment_account: d.payment_account,
		cost_center: d.cost_center,
	});
	loaded.value = true;
}

async function periodChanged() {
	if (!form.start_date || !form.payroll_frequency) return;
	try {
		const d = await call("workbook.period_dates", {
			payroll_frequency: form.payroll_frequency,
			start_date: form.start_date,
			company: form.company,
		});
		form.end_date = d.end_date;
	} catch (e) {
		error.value = e.message;
	}
}

watch(
	() => [form.company, form.start_date, form.end_date, form.branch, form.department, form.designation],
	async () => {
		if (!form.company || !form.start_date || !form.end_date) return;
		openRuns.value = await call("workbook.check_open_runs", { ...form }).catch(() => []);
	},
);

async function create() {
	error.value = "";
	saving.value = true;
	try {
		const name = await call("workbook.create_payroll_entry", { values: form });
		router.push(`/entry/${encodeURIComponent(name)}`);
	} catch (e) {
		error.value = e.message;
	} finally {
		saving.value = false;
	}
}

onMounted(loadDefaults);
</script>
