import { defineModule, defineSettings, s } from "$fanwit";
import type { CommandDefinition } from "$fanwit/commands/types";
import preset from "./presets/icurus.toml?raw";
import theme from "./themes/icurus.toml?raw";

/** In the workspace grammar (ICU-IA-001 §8), set by the shell on its root element. */
const WS = "icurus.area == 'WS'";
const cmd = (id: string, title: string, more: Partial<CommandDefinition> = {}): CommandDefinition => ({ id, title, category: "ICURUS", ...more });

const panels = [
	["Threads", "t"],
	["Results", "r"],
	["Layers", "l"],
	["Regions", "g"],
	["Catalogue", "c"],
	["Data", "d"],
	["Tools", "f"]
] as const;
const views = ["Globe", "Map", "Compare", "3D", "Chart"] as const;

/** ICURUS: the shell, its commands and the keyboard map of ICU-IA-001 §9.4. */
export default defineModule({
	id: "icurus",
	contributes: {
		layoutPresets: [{ id: "icurus", title: "ICURUS", text: preset, description: "The ICURUS shell: reading pages and the Project workspace" }],
		themes: [theme],
		settings: defineSettings("icurus", {
			"api.url": s.string("http://localhost:8000", { title: "API address", description: "The ICURUS API the desktop app talks to. The web build always uses its own origin." }),
			"auth.token": s.secret({ title: "Session token" })
		}),
		views: [{ id: "icurus.shell", title: "ICURUS", icon: "globe", singleton: true, component: () => import("./views/Shell.svelte") }],
		commands: [
			cmd("icurus.ask", "Ask ICURUS or search", { icon: "search" }),
			...panels.map(([name]) => cmd(`icurus.open${name}`, name === "Threads" ? "Back to the chat" : `Open ${name}`, { when: WS })),
			cmd("icurus.togglePaper", "Toggle Paper split", { when: WS }),
			cmd("icurus.toggleMap", "Show or hide the map", { when: WS, icon: "globe" }),
			cmd("icurus.toggleSidebar", "Collapse or expand the sidebar"),
			cmd("icurus.showPipeline", "Show Pipeline", { when: WS }),
			cmd("icurus.showEvidence", "Open Evidence", { when: WS }),
			...views.map((v) => cmd(`icurus.view${v}`, `${v} view`, { when: WS })),
			cmd("icurus.drawRegion", "Draw a Region", { when: WS }),
			cmd("icurus.commentTool", "Comment tool", { when: WS }),
			cmd("icurus.toggleInspector", "Collapse or expand the details under the map", { when: WS }),
			cmd("icurus.runPlan", "Run the plan in review", { when: WS }),
			cmd("icurus.newChat", "New chat", { icon: "square-pen" }),
			cmd("icurus.modeBase", "Ask at Basic depth", { when: WS }),
			cmd("icurus.modeMild", "Ask at Mild depth", { when: WS }),
			cmd("icurus.modeDeep", "Ask at Deep depth", { when: WS }),
			cmd("icurus.cancelAnswer", "Cancel the running answer", { when: WS }),
			cmd("icurus.openTrace", "Why these tools (latest answer)", { when: WS }),
			cmd("icurus.escape", "Close the topmost layer", { palette: false }),
			cmd("icurus.keyboardHelp", "Keyboard help"),
			cmd("icurus.goHome", "Go to Home")
		],
		keybindings: [
			{ key: "mod+k", command: "icurus.ask" },
			...panels.map(([name, key]) => ({ key, command: `icurus.open${name}`, when: WS })),
			{ key: "shift+p", command: "icurus.togglePaper", when: WS },
			{ key: "m", command: "icurus.toggleMap", when: WS },
			{ key: "[", command: "icurus.toggleSidebar" },
			{ key: "p", command: "icurus.showPipeline", when: WS },
			{ key: "e", command: "icurus.showEvidence", when: WS },
			...views.map((v, i) => ({ key: String(i + 1), command: `icurus.view${v}`, when: WS })),
			{ key: "shift+d", command: "icurus.drawRegion", when: WS },
			{ key: "shift+c", command: "icurus.commentTool", when: WS },
			{ key: "]", command: "icurus.toggleInspector", when: WS },
			{ key: "mod+enter", command: "icurus.runPlan", when: `${WS} && icurus.planInReview` },
			{ key: "n", command: "icurus.newChat" },
			{ key: "alt+1", command: "icurus.modeBase", when: WS },
			{ key: "alt+2", command: "icurus.modeMild", when: WS },
			{ key: "alt+3", command: "icurus.modeDeep", when: WS },
			{ key: "shift+/", command: "icurus.keyboardHelp" }
		]
	},
	activate: () => import("./activate")
});
