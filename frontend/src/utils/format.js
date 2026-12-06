const money = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const plain = new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 });

export function fmt(value) {
	if (value === null || value === undefined || value === "") return "";
	const n = Number(value);
	return Number.isFinite(n) ? money.format(n) : String(value);
}

export function num(value) {
	if (value === null || value === undefined || value === "") return "";
	const n = Number(value);
	return Number.isFinite(n) ? plain.format(n) : String(value);
}

export function fmtDate(value) {
	if (!value) return "";
	const [y, m, d] = String(value).slice(0, 10).split("-");
	if (!d) return String(value);
	const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
	return `${Number(d)} ${months[Number(m) - 1]} ${y}`;
}

export function parseNumber(text) {
	if (text === null || text === undefined) return null;
	const cleaned = String(text).replace(/[,\s]/g, "").replace(/^\((.*)\)$/, "-$1");
	if (cleaned === "") return 0;
	const n = Number(cleaned);
	return Number.isFinite(n) ? n : null;
}

export const readonlyReasons = {
	calculated: "Calculated from Base. Change Base or Additional Salary instead.",
	statistical: "A statistical component, calculated from other values.",
	tax: "Tax is calculated from taxable pay. Change the inputs instead.",
	linked: "Comes from another document. Change it there.",
	no_structure: "Assign a salary structure first.",
	locked: "This payroll is locked.",
};

export function addDays(date, days) {
	const d = new Date(`${date}T00:00:00`);
	d.setDate(d.getDate() + days);
	const pad = (n) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
