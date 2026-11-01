import type { ModuleContext } from "$fanwit";
import { nav } from "./nav/nav.svelte";
import { ui } from "./ui.svelte";
import { panes } from "./shell/panes.svelte";
import { toggleMap } from "./workspace/rightpane";
import type { LeftPanel, StageView } from "./nav/url";
import { answers } from "./workspace/answers.svelte";
import { threads } from "./workspace/threads.svelte";
import { newChat } from "./shell/workspace.svelte";

/** The newest research answer in the open Thread. */
const latestAnswer = () => threads.open?.messages.findLast((m) => m.data.answer_id)?.data.answer_id ?? null;

/** Command handlers. Every control in the shell runs one of these, as do keys and the palette. */
export default function activate(ctx: ModuleContext) {
	const h = ctx.commands.handle.bind(ctx.commands);
	const panels: [string, LeftPanel][] = [
		["Results", "results"],
		["Layers", "layers"],
		["Regions", "regions"],
		["Catalogue", "catalogue"],
		["Data", "data"],
		["Tools", "tools"]
	];
	for (const [name, left] of panels) h(`icurus.open${name}`, () => void nav.toggleLeft(left));
	// Threads are the chat itself: T leaves any panel and puts the cursor in the composer
	h("icurus.openThreads", () => void (nav.set({ left: null }), ui.askFocus++));
	h("icurus.toggleMap", () => void toggleMap());
	h("icurus.toggleSidebar", () => void ((panes.collapsed = !panes.collapsed), panes.save()));
	const views: [string, StageView][] = [
		["Globe", "globe"],
		["Map", "map"],
		["Compare", "compare"],
		["3D", "3d"],
		["Chart", "chart"]
	];
	for (const [name, view] of views) h(`icurus.view${name}`, () => void nav.set({ view }));

	h("icurus.togglePaper", () => void nav.set({ split: nav.ws.split === "paper" ? null : "paper" }));
	h("icurus.showPipeline", () => void nav.set({ drawer: nav.ws.drawer === "pipeline" ? null : "pipeline" }));
	h("icurus.showEvidence", () => void nav.set({ drawer: nav.ws.drawer === "evidence" ? null : "evidence" }));
	h("icurus.toggleInspector", () => void (ui.inspectorCollapsed = !ui.inspectorCollapsed));
	h("icurus.drawRegion", () => void ((ui.tool = "draw"), nav.set({ left: "regions" })));
	h("icurus.commentTool", () => void (ui.tool = "comment"));
	h("icurus.ask", () => void (ui.search = !ui.search));
	h("icurus.keyboardHelp", () => void (ui.keyboardHelp = !ui.keyboardHelp));
	h("icurus.goHome", () => void nav.go("/home"));
	h("icurus.newChat", () => void newChat());
	h("icurus.runPlan", () => ui.runPlan?.());
	// research answers (ICU-BE-003 UI-19)
	h("icurus.modeBase", () => void (ui.mode = "base"));
	h("icurus.modeMild", () => void (ui.mode = "mild"));
	h("icurus.modeDeep", () => void (ui.mode = "deep"));
	h("icurus.cancelAnswer", () => {
		const id = latestAnswer();
		if (id && !["complete", "failed", "cancelled"].includes(answers.full[id]?.status ?? answers.live[id]?.status ?? "")) void answers.cancel(id);
	});
	h("icurus.openTrace", () => void (ui.traceFor = latestAnswer()));
	h("icurus.escape", () => {
		if (ui.search) ui.search = false;
		else if (ui.keyboardHelp) ui.keyboardHelp = false;
		else if (ui.tool !== "select") ui.tool = "select";
	});
}
