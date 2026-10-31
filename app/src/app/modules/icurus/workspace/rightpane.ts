import { nav } from "../nav/nav.svelte";
import type { LeftPanel, WorkspaceState } from "../nav/url";

/** Panels that are about the map: opening one brings the map pane with it. */
const MAP_PANELS: LeftPanel[] = ["results", "layers", "regions", "catalogue"];

/**
 * Whether the right pane (map and details, or Paper) is shown. The map is not always on screen: it
 * comes when asked for (`map`), when something is selected, or when a map panel or tab needs it.
 */
export function rightOpen(ws: WorkspaceState) {
	return ws.map || !!ws.sel || ws.split === "paper" || !!ws.drawer || (!!ws.left && MAP_PANELS.includes(ws.left));
}

/** The map is in the right pane (not the Paper), so the chat does not show its own. */
export const mapInPane = (ws: WorkspaceState) => rightOpen(ws) && ws.split !== "paper";

export function closeRight() {
	const ws = nav.ws;
	return nav.set({ map: false, sel: null, split: null, drawer: null, left: ws.left && MAP_PANELS.includes(ws.left) ? null : ws.left });
}

export function toggleMap() {
	return mapInPane(nav.ws) ? closeRight() : nav.set({ map: true, split: null });
}
