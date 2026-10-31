import { defineAppConfig } from "./src/fanwit/config";
import { appModules } from "./src/app/modules";

/**
 * App configuration (Section 3.4). ICURUS replaces the default workbench with its own shell
 * (src/app/modules/icurus): the layout is fixed and the state lives in the URL, so the layout is
 * not persisted, and there are no vaults (the API is the store of record).
 */
export default defineAppConfig({
	modules: appModules,
	data: {
		mode: "global",
		windowState: "global",
		layout: { persist: "none" },
		notifications: { history: "global", retentionDays: 30 }
	},
	layout: { default: "icurus" },
	settings: { "theme.mode": "dark", "theme.light": "icurus", "theme.dark": "icurus" },
	plugins: { allow: ["data"], registries: [] },
	features: { labs: false, devtools: import.meta.env.DEV, manual: import.meta.env.DEV, plugins: false, tray: false, onboarding: false, samples: false }
});
