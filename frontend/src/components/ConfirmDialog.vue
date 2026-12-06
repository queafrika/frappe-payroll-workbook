<template>
	<Dialog v-model:open="open" :title="req.title" size="lg" @after-leave="emit('close')">
		<div class="space-y-2 text-sm">
			<p v-for="(line, i) in req.lines" :key="i" class="text-ink-gray-7">{{ line }}</p>
			<p v-if="req.warning" class="rounded-4 bg-surface-amber-1 p-2 text-ink-amber-6">{{ req.warning }}</p>
			<p v-if="error" class="whitespace-pre-line text-ink-red-8">{{ error }}</p>
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button label="Cancel" @click="open = false" />
				<Button variant="solid" :theme="req.danger ? 'red' : 'gray'" :label="req.confirm || 'Confirm'" :loading="busy" @click="run" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { ref } from "vue";
import { Button, Dialog } from "frappe-ui";

const props = defineProps({ req: Object });
const emit = defineEmits(["close"]);
const open = ref(true);
const busy = ref(false);
const error = ref("");

async function run() {
	busy.value = true;
	error.value = "";
	try {
		await props.req.action();
		open.value = false;
	} catch (e) {
		error.value = e.message;
	} finally {
		busy.value = false;
	}
}
</script>
