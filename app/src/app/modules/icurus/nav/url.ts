/**
 * Workspace URL grammar (ICU-IA-001 §7). Every workspace state is reproducible by URL (IA-R2);
 * navigation pushes history and continuous adjustments replace it (IA-R3).
 */

export type StageView = "globe" | "map" | "compare" | "3d" | "chart";
export type LeftPanel = "threads" | "results" | "layers" | "regions" | "catalogue" | "data" | "tools";
export type DrawerTab = "pipeline" | "evidence" | "log" | "table";
export type EvidenceTab = "data" | "method" | "checks" | "accounting" | "models" | "reproduce";
export type ShareTab = "people" | "snapshots";
export type SelKind = "result" | "region" | "layer" | "dataset" | "tool" | "step" | "block";

export interface Selection {
	kind: SelKind;
	id: string;
}

export interface Camera {
	lon: number;
	lat: number;
	zoom: number;
	bearing: number;
	pitch: number;
}

/** The decoded workspace state. Absent keys are the defaults. */
export interface WorkspaceState {
	view: StageView;
	/** The map is asked for explicitly; otherwise it shows only when a selection or panel needs it. */
	map: boolean;
	left: LeftPanel | null;
	wide: boolean;
	sel: Selection | null;
	thread: string | null;
	split: string | null;
	drawer: DrawerTab | null;
	etab: EvidenceTab | null;
	mask: string | null;
	preview: string | null;
	cmp: string | null;
	a: string | null;
	b: string | null;
	cam: Camera | null;
	layers: string[] | null;
	q: string | null;
	comment: string | null;
	share: ShareTab | null;
}

export type Param = keyof WorkspaceState;

/** IA §7 history column: which parameters push and which replace. */
export const HISTORY: Record<Param, "push" | "replace"> = {
	view: "push",
	map: "push",
	left: "push",
	wide: "replace",
	sel: "push",
	thread: "push",
	split: "push",
	drawer: "push",
	etab: "replace",
	mask: "replace",
	preview: "replace",
	cmp: "push",
	a: "replace",
	b: "replace",
	cam: "replace",
	layers: "replace",
	q: "replace",
	comment: "push",
	share: "push"
};

/** Canonical parameter order in written URLs, so equal states give equal links. */
const ORDER: Param[] = ["view", "map", "left", "wide", "sel", "thread", "split", "drawer", "etab", "mask", "preview", "cmp", "a", "b", "cam", "layers", "q", "comment", "share"];

const VIEWS: StageView[] = ["globe", "map", "compare", "3d", "chart"];
const LEFTS: LeftPanel[] = ["threads", "results", "layers", "regions", "catalogue", "data", "tools"];
const DRAWERS: DrawerTab[] = ["pipeline", "evidence", "log", "table"];
const ETABS: EvidenceTab[] = ["data", "method", "checks", "accounting", "models", "reproduce"];
const SHARES: ShareTab[] = ["people", "snapshots"];
const SELS: SelKind[] = ["result", "region", "layer", "dataset", "tool", "step", "block"];
/** Panels that may go wide (IA §8.3). */
export const WIDE_PANELS: LeftPanel[] = ["catalogue", "threads", "tools"];

const oneOf = <T extends string>(list: readonly T[], v: string | null): T | null => (v !== null && (list as readonly string[]).includes(v) ? (v as T) : null);

export const DEFAULT_STATE: WorkspaceState = {
	view: "globe",
	map: false,
	left: null,
	wide: false,
	sel: null,
	thread: null,
	split: null,
	drawer: null,
	etab: null,
	mask: null,
	preview: null,
	cmp: null,
	a: null,
	b: null,
	cam: null,
	layers: null,
	q: null,
	comment: null,
	share: null
};

export function parseSel(v: string | null): Selection | null {
	if (!v) return null;
	const i = v.indexOf(":");
	if (i < 1) return null;
	const kind = oneOf(SELS, v.slice(0, i));
	const id = v.slice(i + 1);
	return kind && id ? { kind, id } : null;
}

export const formatSel = (s: Selection): string => `${s.kind}:${s.id}`;

export function parseCam(v: string | null): Camera | null {
	if (!v) return null;
	const n = v.split(",").map(Number);
	if (n.length !== 5 || n.some((x) => !Number.isFinite(x))) return null;
	const [lon, lat, zoom, bearing, pitch] = n;
	if (Math.abs(lon) > 180 || Math.abs(lat) > 90) return null;
	return { lon, lat, zoom, bearing, pitch };
}

const round = (x: number, d: number) => Number(x.toFixed(d));
export const formatCam = (c: Camera): string => [round(c.lon, 4), round(c.lat, 4), round(c.zoom, 2), round(c.bearing, 1), round(c.pitch, 1)].join(",");

const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** Decodes search params; unknown or invalid values fall back to the default. */
export function decode(params: URLSearchParams): WorkspaceState {
	const g = (k: string) => params.get(k);
	const left = oneOf(LEFTS, g("left"));
	return {
		view: oneOf(VIEWS, g("view")) ?? "globe",
		map: g("map") === "1",
		left,
		wide: g("wide") === "1" && !!left && WIDE_PANELS.includes(left),
		sel: parseSel(g("sel")),
		thread: g("thread") || null,
		split: g("split") || null,
		drawer: oneOf(DRAWERS, g("drawer")),
		etab: oneOf(ETABS, g("etab")),
		mask: g("mask") || null,
		preview: g("preview") || null,
		cmp: g("cmp") || null,
		a: ISO.test(g("a") ?? "") ? g("a") : null,
		b: ISO.test(g("b") ?? "") ? g("b") : null,
		cam: parseCam(g("cam")),
		layers: g("layers") ? g("layers")!.split(",").filter(Boolean) : null,
		q: g("q") || null,
		comment: g("comment") || null,
		share: oneOf(SHARES, g("share"))
	};
}

function encodeValue(k: Param, s: WorkspaceState): string | null {
	const v = s[k];
	if (v === null || v === false) return null;
	if (k === "view") return v === "globe" ? null : (v as string);
	if (k === "wide" || k === "map") return "1";
	if (k === "sel") return formatSel(v as Selection);
	if (k === "cam") return formatCam(v as Camera);
	if (k === "layers") return (v as string[]).join(",") || null;
	return String(v);
}

/** Encodes a state as a query string (without "?"), in canonical order, defaults omitted. */
export function encode(s: WorkspaceState): string {
	const parts: string[] = [];
	for (const k of ORDER) {
		const v = encodeValue(k, s);
		// keep ":" and "," readable, as in the IA examples
		if (v !== null) parts.push(`${k}=${encodeURIComponent(v).replace(/%3A/g, ":").replace(/%2C/g, ",")}`);
	}
	return parts.join("&");
}

/** Push if any changed parameter pushes, otherwise replace (IA-R3). */
export function historyFor(prev: WorkspaceState, next: WorkspaceState): "push" | "replace" | "none" {
	let mode: "push" | "replace" | "none" = "none";
	for (const k of ORDER) {
		if (encodeValue(k, prev) === encodeValue(k, next)) continue;
		if (HISTORY[k] === "push") return "push";
		mode = "replace";
	}
	return mode;
}

/** Applies a patch with the shell's own rules: going wide collapses the Inspector elsewhere; narrow panels drop `wide`. */
export function patch(s: WorkspaceState, p: Partial<WorkspaceState>): WorkspaceState {
	const next = { ...s, ...p };
	if (!next.left || !WIDE_PANELS.includes(next.left)) next.wide = false;
	if (next.drawer !== "evidence") next.etab = null;
	else if (!next.etab) next.etab = "data";
	return next;
}
