<template>
	<Dialog v-model:open="open" :title="mode === 'draft' ? 'Send draft payslips for review' : 'Send final payslips'" size="3xl" @after-leave="emit('close')">
		<div class="space-y-4 text-sm">
			<div v-if="!info" class="text-ink-gray-5">Loading...</div>
			<template v-else>
				<p v-if="info.no_outgoing_account" class="rounded-4 bg-surface-red-1 p-2 text-ink-red-8">
					There is no default outgoing email account, so nothing will go out until one is set up.
				</p>
				<p v-if="mode === 'final' && info.hrms_emails_on_submit" class="rounded-4 bg-surface-amber-1 p-2 text-ink-amber-6">
					HRMS already emails slips on submit (Payroll Settings). Turn one of the two off so staff do not get the slip twice.
				</p>
				<div class="flex gap-4">
					<label class="flex items-center gap-2"><input type="radio" value="all" v-model="who" /> Everyone ready ({{ info.ready.length }})</label>
					<label class="flex items-center gap-2"><input type="radio" value="filter" v-model="who" /> Current filter ({{ filteredReady.length }})</label>
					<label v-if="mode === 'draft'" class="flex items-center gap-2">
						<input type="radio" value="changed" v-model="who" /> Changed since draft sent ({{ changedReady.length }})
					</label>
				</div>
				<div class="grid grid-cols-2 gap-3">
					<FormControl type="select" label="Email template" v-model="template" :options="info.templates" />
					<FormControl type="select" label="Preview for" v-model="previewFor" :options="info.ready.map((e) => ({ label: nameOf(e), value: e }))" />
				</div>
				<p v-if="mode === 'draft'" class="text-ink-gray-6">
					Staff get {{ info.review_window_hours }} hours to reply with corrections. The deadline is set when you send.
				</p>
				<div v-if="preview" class="rounded-4 border p-3">
					<div class="mb-2 font-medium">{{ preview.subject }}</div>
					<div class="prose prose-sm max-w-none" v-html="preview.body" />
				</div>
				<div v-if="info.skipped.length" class="rounded-4 bg-surface-gray-2 p-2">
					<div class="mb-1 font-medium">Skipped ({{ info.skipped.length }})</div>
					<div v-for="s in info.skipped" :key="s.employee">{{ s.employee_name }}: {{ s.reason }}</div>
				</div>
				<div v-if="progress" class="text-ink-gray-7">
					Sent {{ progress.sent || 0 }}, {{ progress.done || 0 }} of {{ progress.total || recipients.length }} done.
					<div v-if="progress.failed?.length" class="text-ink-red-8">
						Failed: <span v-for="f in progress.failed" :key="f.employee">{{ nameOf(f.employee) }} ({{ f.error }}) </span>
						<a class="underline" href="/app/email-queue?status=Error" target="_blank">Email Queue</a>
					</div>
				</div>
			</template>
			<p v-if="error" class="text-ink-red-8">{{ error }}</p>
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Close" @click="open = false" />
				<Button variant="solid" :label="`Send ${recipients.length}`" :loading="sending" :disabled="!recipients.length || !template || done" @click="send" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { Button, Dialog, FormControl } from "frappe-ui";
import { call } from "@/api";
import { onEvent } from "@/socket";

const props = defineProps({ payrollEntry: String, mode: String, rows: Object, filtered: Array });
const emit = defineEmits(["close", "sent"]);

const open = ref(true);
const info = ref(null);
const who = ref("all");
const template = ref("");
const previewFor = ref("");
const preview = ref(null);
const error = ref("");
const sending = ref(false);
const done = ref(false);
const progress = ref(null);
let requestId = null;

const nameOf = (e) => props.rows[e]?.employee_name || e;
const filteredReady = computed(() => (info.value?.ready || []).filter((e) => props.filtered.includes(e)));
const changedReady = computed(() => (info.value?.ready || []).filter((e) => props.rows[e]?.email === "Changed since draft sent"));
const recipients = computed(() =>
	who.value === "filter" ? filteredReady.value : who.value === "changed" ? changedReady.value : info.value?.ready || [],
);

async function loadPreview() {
	if (!previewFor.value || !template.value) return;
	preview.value = await call("emails.preview_email", {
		payroll_entry: props.payrollEntry,
		employee: previewFor.value,
		mode: props.mode,
		template: template.value,
	}).catch((e) => ((error.value = e.message), null));
}
watch([previewFor, template], loadPreview);

async function send() {
	sending.value = true;
	error.value = "";
	try {
		const res = await call("emails.send_payslips", {
			payroll_entry: props.payrollEntry,
			employees: recipients.value,
			mode: props.mode,
			template: template.value,
		});
		requestId = res.request_id;
		progress.value = { total: res.count, done: 0, sent: 0 };
	} catch (e) {
		error.value = e.message;
		sending.value = false;
	}
}

const off = onEvent("payroll_workbook_email", (msg) => {
	if (msg.request_id !== requestId) return;
	progress.value = { ...progress.value, ...msg };
	if (msg.finished) {
		sending.value = false;
		done.value = true;
		emit("sent");
	}
});
onUnmounted(off);

onMounted(async () => {
	try {
		info.value = await call("emails.send_dialog", { payroll_entry: props.payrollEntry, mode: props.mode }, { get: true });
		template.value = info.value.template || info.value.templates[0] || "";
		previewFor.value = info.value.ready[0] || "";
		if (props.mode === "draft" && changedReady.value.length) who.value = "changed";
	} catch (e) {
		error.value = e.message;
	}
});
</script>
