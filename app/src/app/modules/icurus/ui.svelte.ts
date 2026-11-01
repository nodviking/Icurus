/**
 * Shell state that is personal and transient, so it is not in the URL (ICU-IA-001 §7.3):
 * Inspector collapse, the active canvas tool, the keyboard help overlay, focus requests.
 */
export type CanvasTool = "select" | "draw" | "measure" | "comment";

const MODE_KEY = "icurus.mode";
function savedMode(): import("./api/types").Mode {
	try {
		const m = localStorage.getItem(MODE_KEY);
		return m === "mild" || m === "deep" ? m : "base";
	} catch {
		return "base";
	}
}

const AUTO_RUN_KEY = "icurus.autoRunDeep";
function savedAutoRun() {
	try {
		return localStorage.getItem(AUTO_RUN_KEY) === "1";
	} catch {
		return false;
	}
}

class ShellUi {
	/** Deep Research stops at its Plan sheet unless the user chose to skip that review. */
	#autoRunDeep = $state(savedAutoRun());
	get autoRunDeep() {
		return this.#autoRunDeep;
	}
	set autoRunDeep(on: boolean) {
		this.#autoRunDeep = on;
		try {
			localStorage.setItem(AUTO_RUN_KEY, on ? "1" : "0");
		} catch {
			/* private window: the choice lasts for this page */
		}
	}
	/** The research depth of the Ask bar (UI-1): Basic, Mild or Deep; remembered per browser. */
	#mode = $state(savedMode());
	get mode() {
		return this.#mode;
	}
	set mode(m: import("./api/types").Mode) {
		this.#mode = m;
		try {
			localStorage.setItem(MODE_KEY, m);
		} catch {
			/* private window: the choice lasts for this page */
		}
	}
	inspectorCollapsed = $state(false);
	tool = $state<CanvasTool>("select");
	keyboardHelp = $state(false);
	/** Bumped to ask the composer to take focus. */
	askFocus = $state(0);
	/** The search and command palette (Ctrl K). */
	search = $state(false);
	/** The 15 scientific research conversations showcase modal / gallery. */
	showcase = $state(false);
	/** A Region chip waiting to go into the composer ("Ask about this Region", WS-06.c). */
	askRegion = $state<{ id: string; name: string } | null>(null);
	/** A target chip that is not a Region: a sky object, solar region, lunar feature or station (UI-1). */
	askTarget = $state<{ frame: import("./api/types").Frame; text: string; name: string } | null>(null);
	/** A clarifying question answered by drawing ("I will draw it", WS-02.d). */
	drawFor = $state<import("./api/types").MessageT | null>(null);
	/** Text to place in the composer (examples, scope suggestions); the user still presses Enter. */
	composerText = $state<string | null>(null);
	/** The answer whose "Why these tools" should open (icurus.openTrace). */
	traceFor = $state<string | null>(null);
	/** The plan in review's Run, for Ctrl + Enter (IA §9.4). */
	runPlan = $state<(() => void) | null>(null);
	/** A draft plan shown in the Pipeline drawer ("Edit steps"). */
	draftPlan = $state<import("./api/types").PlanView | null>(null);
	/** The Pipeline being edited in the drawer, with its latest validation (WS-05.b). */
	editPlan = $state<import("./api/types").PlanView | null>(null);
}

export const ui = new ShellUi();
