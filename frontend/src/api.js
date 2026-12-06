const base = "/api/method/payroll_workbook.api.";

function messageOf(data, status) {
	if (data?._server_messages) {
		try {
			const msgs = JSON.parse(data._server_messages).map((m) => JSON.parse(m).message);
			return msgs.join("\n");
		} catch {
			/* fall through */
		}
	}
	if (data?.exception) return data.exception.split(":").slice(1).join(":").trim() || data.exception;
	return `Request failed (${status})`;
}

export class ApiError extends Error {
	constructor(message, data) {
		super(message);
		this.data = data;
	}
}

export async function call(method, args = {}, { get = false } = {}) {
	const url = method.startsWith("frappe.") ? `/api/method/${method}` : base + method;
	const headers = { Accept: "application/json", "X-Frappe-CSRF-Token": window.csrf_token };
	let res;
	if (get) {
		const q = new URLSearchParams();
		for (const [k, v] of Object.entries(args)) {
			if (v !== undefined && v !== null) q.set(k, typeof v === "object" ? JSON.stringify(v) : v);
		}
		res = await fetch(`${url}?${q}`, { headers });
	} else {
		headers["Content-Type"] = "application/json";
		res = await fetch(url, { method: "POST", headers, body: JSON.stringify(args) });
	}
	let data = {};
	try {
		data = await res.json();
	} catch {
		/* empty body */
	}
	if (!res.ok || data.exc_type) {
		if (res.status === 403 && data.exc_type === "CSRFTokenError") window.location.reload();
		throw new ApiError(stripHtml(messageOf(data, res.status)), data);
	}
	return data.message;
}

export function download(method, args = {}) {
	const form = document.createElement("form");
	form.method = "POST";
	form.action = base + method;
	form.target = "_blank";
	const all = { ...args, csrf_token: window.csrf_token };
	for (const [k, v] of Object.entries(all)) {
		if (v === undefined || v === null) continue;
		const input = document.createElement("input");
		input.type = "hidden";
		input.name = k;
		input.value = typeof v === "object" ? JSON.stringify(v) : v;
		form.appendChild(input);
	}
	document.body.appendChild(form);
	form.submit();
	form.remove();
}

export function stripHtml(text) {
	const div = document.createElement("div");
	div.innerHTML = String(text ?? "").replace(/<br\s*\/?>/gi, "\n");
	return div.textContent || "";
}

export const searchLink = (doctype, txt, filters) =>
	fetch("/api/method/frappe.desk.search.search_link", {
		method: "POST",
		headers: {
			"Content-Type": "application/json",
			Accept: "application/json",
			"X-Frappe-CSRF-Token": window.csrf_token,
		},
		body: JSON.stringify({ doctype, txt, filters, page_length: 20 }),
	})
		.then((r) => r.json())
		.then((d) => (d.message || d.results || []).map((r) => r.value));
