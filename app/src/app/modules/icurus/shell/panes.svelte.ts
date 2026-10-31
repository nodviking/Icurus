/**
 * Pane sizes of the workspace, personal to this browser (ICU-IA-001 §7.3: not in the URL). Every
 * divider can be dragged; widths are clamped and remembered between sessions.
 */
const KEY = "icurus.panes";

export const PANE_LIMITS = {
	sidebar: [200, 420, 260],
	sidebarPanel: [280, 760, 340],
	right: [360, 1100, 540],
	detail: [0.2, 0.8, 0.52]
} as const;

type Saved = { sidebar: number; sidebarPanel: number; right: number; detail: number; collapsed: boolean; sections: Record<string, boolean> };

function load(): Partial<Saved> {
	try {
		return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Saved>;
	} catch {
		return {};
	}
}

const clamp = (v: number, [lo, hi]: readonly [number, number, number]) => Math.min(hi, Math.max(lo, v));

class Panes {
	sidebar = $state<number>(PANE_LIMITS.sidebar[2]);
	sidebarPanel = $state<number>(PANE_LIMITS.sidebarPanel[2]);
	right = $state<number>(PANE_LIMITS.right[2]);
	/** The map's share of the right pane's height; the details tabs take the rest. */
	detail = $state<number>(PANE_LIMITS.detail[2]);
	collapsed = $state(false);
	/** The window is too narrow for the full sidebar next to the chat and the right pane: it shows as a rail for now, without changing the saved choice. */
	forcedRail = $state(false);
	get rail() {
		return this.collapsed || this.forcedRail;
	}
	/** Sidebar sections the user folded away. */
	sections = $state<Record<string, boolean>>({});

	constructor() {
		if (typeof window === "undefined") return;
		const s = load();
		if (typeof s.sidebar === "number") this.sidebar = clamp(s.sidebar, PANE_LIMITS.sidebar);
		if (typeof s.sidebarPanel === "number") this.sidebarPanel = clamp(s.sidebarPanel, PANE_LIMITS.sidebarPanel);
		if (typeof s.right === "number") this.right = clamp(s.right, PANE_LIMITS.right);
		if (typeof s.detail === "number") this.detail = clamp(s.detail, PANE_LIMITS.detail);
		this.collapsed = !!s.collapsed;
		this.sections = s.sections ?? {};
	}

	resize(which: "sidebar" | "sidebarPanel" | "right" | "detail", value: number) {
		this[which] = clamp(value, PANE_LIMITS[which]);
	}
	reset(which: "sidebar" | "sidebarPanel" | "right" | "detail") {
		this[which] = PANE_LIMITS[which][2];
		this.save();
	}
	toggleSection(id: string) {
		this.sections = { ...this.sections, [id]: !this.sections[id] };
		this.save();
	}
	save() {
		try {
			localStorage.setItem(KEY, JSON.stringify({ sidebar: this.sidebar, sidebarPanel: this.sidebarPanel, right: this.right, detail: this.detail, collapsed: this.collapsed, sections: this.sections }));
		} catch {
			// private windows and blocked storage: sizes last for this session only
		}
	}
}

export const panes = new Panes();
