<template>
	<aside class="flex h-full w-96 shrink-0 flex-col border-l bg-surface-base">
		<div class="flex items-center gap-1 border-b px-2 py-1.5">
			<button
				v-for="t in tabs"
				:key="t.key"
				class="rounded-4 px-2 py-1 text-sm"
				:class="tab === t.key ? 'bg-surface-gray-3 font-medium' : 'text-ink-gray-6 hover:bg-surface-gray-2'"
				@click="emit('tab', t.key)"
			>
				{{ t.label }}
			</button>
			<button class="ml-auto px-2 text-ink-gray-5 hover:text-ink-gray-8" @click="emit('close')">Close</button>
		</div>

		<div class="flex-1 overflow-auto p-3 text-sm">
			<!-- Exceptions -->
			<template v-if="tab === 'exceptions'">
				<div v-if="!exceptions.length" class="text-ink-gray-5">No exceptions.</div>
				<div v-for="sev in ['Blocking', 'Warning', 'Info']" :key="sev">
					<template v-if="bySeverity[sev].length">
						<div class="mb-1 mt-3 text-xs-semibold uppercase text-ink-gray-5">{{ sev }} ({{ bySeverity[sev].length }})</div>
						<div
							v-for="x in bySeverity[sev]"
							:key="x.id"
							class="mb-1 cursor-pointer rounded-4 border p-2 hover:bg-surface-gray-1"
							:class="{ 'opacity-60': x.acknowledged }"
							@click="emit('jump', x.employee, x.column)"
						>
							<div class="font-medium">{{ nameOf(x.employee) }}</div>
							<div class="text-ink-gray-7">{{ x.message }}</div>
							<div v-if="canEdit" class="mt-1 flex gap-3 text-xs">
								<button
									v-if="x.severity === 'Warning' && !x.acknowledged"
									class="text-ink-blue-6 hover:underline"
									@click.stop="ack(x, 'Acknowledgement')"
								>
									Acknowledge
								</button>
								<template v-if="x.code === 'no_structure'">
									<button class="text-ink-blue-6 hover:underline" @click.stop="emit('assign', x.employee)">Assign a structure</button>
									<button v-if="!inRun(x.employee)" class="text-ink-blue-6 hover:underline" @click.stop="ack(x, 'Exclusion')">
										Exclude from the run
									</button>
								</template>
								<button
									v-if="['inactive', 'no_structure'].includes(x.code) && inRun(x.employee) && stage === 'draft'"
									class="text-ink-red-8 hover:underline"
									@click.stop="emit('exclude', x.employee)"
								>
									Remove from the run
								</button>
							</div>
						</div>
					</template>
				</div>
			</template>

			<!-- Notes -->
			<template v-else-if="tab === 'notes'">
				<div v-if="!notes.length" class="text-ink-gray-5">No notes. Right-click a cell to add one.</div>
				<div
					v-for="n in notes"
					:key="n.name"
					class="mb-2 cursor-pointer rounded-4 border p-2 hover:bg-surface-gray-1"
					:class="{ 'opacity-60': n.resolved }"
					@click="emit('jump', n.employee, n.column_key)"
				>
					<div class="text-xs text-ink-gray-5">{{ nameOf(n.employee) }} {{ columnLabel(n.column_key) }}</div>
					<div class="whitespace-pre-line">{{ n.content }}</div>
					<div class="mt-1 flex justify-between text-xs text-ink-gray-5">
						<span>{{ n.owner }}</span>
						<button class="text-ink-blue-6 hover:underline" @click.stop="resolve(n)">
							{{ n.resolved ? "Reopen" : "Resolve" }}
						</button>
					</div>
				</div>
			</template>

			<!-- History -->
			<template v-else-if="tab === 'history'">
				<div v-if="historyLoading" class="text-ink-gray-5">Loading...</div>
				<div v-else-if="!history.length" class="text-ink-gray-5">Nothing applied yet.</div>
				<div v-for="h in history" :key="h.name" class="mb-2 border-b pb-2">
					<div class="flex justify-between text-xs text-ink-gray-5">
						<span>{{ h.owner }}</span><span>{{ h.creation.slice(0, 16) }}</span>
					</div>
					<div>
						<span class="font-medium">{{ h.employee_name || h.employee }}</span>, {{ h.component }}:
						{{ h.action }}
						<span v-if="h.old_value || h.new_value">({{ h.old_value || "blank" }} to {{ h.new_value || "blank" }})</span>
					</div>
					<a class="text-xs text-ink-blue-6 hover:underline" :href="docUrl(h)" target="_blank">{{ h.document_name }}</a>
					<div v-if="h.note" class="text-xs text-ink-gray-6">{{ h.note }}</div>
				</div>
				<a class="text-xs text-ink-blue-6 hover:underline" :href="`/app/payroll-workbook-change-log?payroll_entry=${encodeURIComponent(payrollEntry)}`" target="_blank">
					Open as a report
				</a>
			</template>

			<!-- Settings -->
			<template v-else-if="tab === 'settings'">
				<p class="mb-3 text-ink-gray-5">Settings for {{ company }}. Changes apply when the workbook reloads.</p>
				<div class="space-y-2">
					<label v-for="f in toggles" :key="f.key" class="flex items-center gap-2">
						<input type="checkbox" v-model="draft[f.key]" /> {{ f.label }}
					</label>
					<FormControl type="number" label="Variance threshold %" v-model="draft.variance_threshold" />
					<FormControl type="number" label="Build in the background above N employees" v-model="draft.background_threshold" />
					<FormControl type="number" label="Payslip review window (hours)" v-model="draft.review_window_hours" />
				</div>
				<div class="mt-4 flex items-center gap-2">
					<Button variant="solid" label="Save" :loading="saving" @click="saveSettings" />
					<a class="text-xs text-ink-blue-6 hover:underline" :href="`/app/payroll-workbook-settings/${encodeURIComponent(company)}`" target="_blank">
						All settings
					</a>
				</div>
				<p v-if="settingsError" class="mt-2 text-ink-red-8">{{ settingsError }}</p>
			</template>
		</div>
	</aside>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { Button, FormControl, toast } from "frappe-ui";
import { call } from "@/api";

const props = defineProps({
	tab: String,
	payrollEntry: String,
	company: String,
	stage: String,
	canEdit: Boolean,
	exceptions: Array,
	notes: Array,
	rows: Object,
	columns: Array,
	settings: Object,
});
const emit = defineEmits(["tab", "close", "jump", "assign", "exclude", "reload", "notes-changed"]);

const tabs = [
	{ key: "exceptions", label: "Exceptions" },
	{ key: "notes", label: "Notes" },
	{ key: "history", label: "History" },
	{ key: "settings", label: "Settings" },
];
const toggles = [
	{ key: "show_statistical", label: "Show statistical components" },
	{ key: "enable_variance", label: "Variance against last month" },
	{ key: "enable_employer_cost", label: "Employer cost columns" },
	{ key: "enable_change_log", label: "Change history" },
	{ key: "enable_notes", label: "Cell notes" },
	{ key: "enable_remittance", label: "Remittance summary" },
	{ key: "enable_bank_file", label: "Bank file" },
	{ key: "open_after_create", label: "Open the workbook after a Payroll Entry is created" },
];

const bySeverity = computed(() => {
	const out = { Blocking: [], Warning: [], Info: [] };
	for (const x of props.exceptions) (out[x.severity] || out.Info).push(x);
	return out;
});

const nameOf = (e) => (e && props.rows[e] ? props.rows[e].employee_name : e || "");
const inRun = (e) => props.rows[e]?.in_run;
const columnLabel = (k) => props.columns.find((c) => c.key === k)?.label || "";
const docUrl = (h) => `/app/${h.document_type.toLowerCase().replaceAll(" ", "-")}/${encodeURIComponent(h.document_name)}`;

async function ack(x, kind) {
	const note = window.prompt(kind === "Exclusion" ? "Why is this employee left out of the run?" : "Why is this fine?");
	if (!note) return;
	try {
		await call("notes.acknowledge", { payroll_entry: props.payrollEntry, exception_id: x.id, note, kind });
		x.acknowledged = 1;
		if (kind === "Exclusion") emit("reload");
	} catch (e) {
		toast.error(e.message);
	}
}

async function resolve(n) {
	try {
		const doc = await call("notes.resolve_note", { name: n.name, resolved: n.resolved ? 0 : 1 });
		n.resolved = doc.resolved;
		emit("notes-changed");
	} catch (e) {
		toast.error(e.message);
	}
}

const history = ref([]);
const historyLoading = ref(false);
async function loadHistory() {
	historyLoading.value = true;
	history.value = await call("notes.change_history", { payroll_entry: props.payrollEntry }, { get: true })
		.catch(() => [])
		.finally(() => (historyLoading.value = false));
}

const draft = reactive({});
const saving = ref(false);
const settingsError = ref("");
async function saveSettings() {
	saving.value = true;
	settingsError.value = "";
	const values = {};
	for (const f of toggles) values[f.key] = draft[f.key] ? 1 : 0;
	for (const k of ["variance_threshold", "background_threshold", "review_window_hours"]) values[k] = Number(draft[k] || 0);
	try {
		if (props.settings.exists) {
			await call("frappe.client.set_value", { doctype: "Payroll Workbook Settings", name: props.company, fieldname: values });
		} else {
			await call("frappe.client.insert", { doc: { doctype: "Payroll Workbook Settings", company: props.company, ...values } });
		}
		toast.success("Settings saved");
		emit("reload");
	} catch (e) {
		settingsError.value = e.message;
	} finally {
		saving.value = false;
	}
}

watch(
	() => props.tab,
	(t) => {
		if (t === "history") loadHistory();
		if (t === "settings") Object.assign(draft, props.settings);
	},
	{ immediate: true },
);
</script>
