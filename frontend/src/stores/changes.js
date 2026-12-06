import { computed, reactive } from "vue";

// Staged edits live only in the browser until Apply. Undo and redo walk snapshots of the list.
const state = reactive({ list: [], undo: [], redo: [], seq: 0 });

export function changeKey(c) {
	return [c.employee, c.key, c.target || ""].join("|");
}

function snapshot() {
	state.undo.push(JSON.stringify(state.list));
	if (state.undo.length > 200) state.undo.shift();
	state.redo = [];
}

export const changes = {
	state,
	list: computed(() => state.list),
	count: computed(() => state.list.length),
	canUndo: computed(() => state.undo.length > 0),
	canRedo: computed(() => state.redo.length > 0),

	stage(items) {
		items = Array.isArray(items) ? items : [items];
		if (!items.length) return [];
		snapshot();
		for (const item of items) {
			item.id = item.id || `c${++state.seq}`;
			const k = changeKey(item);
			const i = state.list.findIndex((c) => changeKey(c) === k);
			if (i >= 0) state.list.splice(i, 1, item);
			else state.list.push(item);
		}
		return items.map((c) => c.employee);
	},

	remove(ids) {
		const set = new Set(Array.isArray(ids) ? ids : [ids]);
		const gone = state.list.filter((c) => set.has(c.id)).map((c) => c.employee);
		if (!gone.length) return [];
		snapshot();
		state.list = state.list.filter((c) => !set.has(c.id));
		return gone;
	},

	removeEmployees(employees) {
		const set = new Set(employees);
		state.list = state.list.filter((c) => !set.has(c.employee));
	},

	undo() {
		if (!state.undo.length) return [];
		const before = state.list;
		state.redo.push(JSON.stringify(state.list));
		state.list = JSON.parse(state.undo.pop());
		return touched(before, state.list);
	},

	redo() {
		if (!state.redo.length) return [];
		const before = state.list;
		state.undo.push(JSON.stringify(state.list));
		state.list = JSON.parse(state.redo.pop());
		return touched(before, state.list);
	},

	clear() {
		state.list = [];
		state.undo = [];
		state.redo = [];
	},

	forEmployee(employee) {
		return state.list.filter((c) => c.employee === employee);
	},

	has(employee, key) {
		return state.list.some((c) => c.employee === employee && c.key === key);
	},

	employees() {
		return [...new Set(state.list.map((c) => c.employee))];
	},
};

function touched(a, b) {
	const out = new Set();
	const ka = new Map(a.map((c) => [changeKey(c), JSON.stringify(c)]));
	const kb = new Map(b.map((c) => [changeKey(c), JSON.stringify(c)]));
	for (const c of [...a, ...b]) {
		const k = changeKey(c);
		if (ka.get(k) !== kb.get(k)) out.add(c.employee);
	}
	return [...out];
}
