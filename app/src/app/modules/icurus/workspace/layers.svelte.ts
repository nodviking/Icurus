import { nav } from "../nav/nav.svelte";
import { data } from "./data.svelte";
import type { Layer } from "../api/types";

/**
 * Which Layers are on the stage. Visibility is personal and lives in the URL (`layers=`, replace).
 * Without an explicit list, the selected Result's after-checks layer is shown (DQ-3).
 */
export function visibleLayers(): Layer[] {
	const all = data.layers ?? [];
	const ids = nav.ws.layers;
	if (ids) return ids.map((id) => all.find((l) => l.id === id)).filter((l): l is Layer => !!l);
	const sel = nav.ws.sel;
	if (sel?.kind === "result") return all.filter((l) => l.source === `result:${sel.id}` && l.kind === "result");
	if (sel?.kind === "layer") return all.filter((l) => l.id === sel.id);
	return [];
}

export function setVisible(ids: string[]) {
	return nav.set({ layers: ids });
}

export function toggleLayer(id: string) {
	const cur = visibleLayers().map((l) => l.id);
	return setVisible(cur.includes(id) ? cur.filter((x) => x !== id) : [id, ...cur]);
}
