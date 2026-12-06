import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";
import "./index.css";
import App from "./App.vue";

const router = createRouter({
	history: createWebHistory("/payroll-workbook"),
	routes: [
		{ path: "/", name: "Home", component: () => import("./pages/Home.vue") },
		{ path: "/new", name: "NewRun", component: () => import("./pages/NewRun.vue") },
		{ path: "/entry/:name", name: "Workbook", component: () => import("./pages/Workbook.vue"), props: true },
	],
});

createApp(App).use(router).mount("#app");
