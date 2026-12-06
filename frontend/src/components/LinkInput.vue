<template>
	<div>
		<label v-if="label" class="mb-1 block text-xs text-ink-gray-5">{{ label }}</label>
		<input
			class="form-input block h-7 w-full rounded-4 border-outline-gray-2 bg-surface-gray-2 px-2 text-base focus:bg-surface-base"
			:list="id"
			:value="modelValue"
			:placeholder="placeholder"
			@input="onInput"
			@change="$emit('update:modelValue', $event.target.value || null)"
		/>
		<datalist :id="id">
			<option v-for="o in options" :key="o" :value="o" />
		</datalist>
	</div>
</template>

<script setup>
import { ref } from "vue";
import { searchLink } from "@/api";

const props = defineProps({
	modelValue: String,
	doctype: { type: String, required: true },
	label: String,
	placeholder: String,
	filters: Object,
});
defineEmits(["update:modelValue"]);
const id = `link-${Math.random().toString(36).slice(2)}`;
const options = ref([]);
let timer = null;

function onInput(e) {
	clearTimeout(timer);
	const txt = e.target.value;
	timer = setTimeout(async () => {
		options.value = await searchLink(props.doctype, txt, props.filters).catch(() => []);
	}, 200);
}
searchLink(props.doctype, "", props.filters).then((r) => (options.value = r)).catch(() => {});
</script>
