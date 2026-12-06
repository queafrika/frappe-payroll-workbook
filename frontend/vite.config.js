import path from "path";
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import frappeui from "frappe-ui/vite";

export default defineConfig({
	plugins: [
		frappeui({
			frontendRoute: "/payroll-workbook",
			frappeProxy: true,
			jinjaBootData: true,
			buildConfig: {
				outDir: "../payroll_workbook/public/frontend",
				indexHtmlPath: "../payroll_workbook/www/payroll-workbook.html",
				baseUrl: "/assets/payroll_workbook/frontend/",
			},
		}),
		vue(),
	],
	resolve: { alias: { "@": path.resolve(__dirname, "src") } },
	build: { chunkSizeWarningLimit: 2500 },
});
