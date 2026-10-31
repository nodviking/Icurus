import type { Map as MlMap } from "maplibre-gl";
import type { Place } from "../../api/types";

/** The live map instance, for the zoom buttons, Region drawing and Result layers. */
class StageState {
	map = $state.raw<MlMap | null>(null);
	basemap = $state<"imagery" | "streets">("imagery");
	legend = $state(false);
	/** Place matches drawn at their true extents while choosing (WS-06.d). */
	candidates = $state<Place[]>([]);
	/** Layers whose tiles failed (WS-07.b): the row says so, other layers keep working. */
	failedLayers = $state<Record<string, boolean>>({});
	retryNonce = $state(0);
	/** A geometry to frame once (the stage flies to the place being planned, WS-02.c). */
	flyTo = $state.raw<GeoJSON.Geometry | null>(null);
	/** Where a new pinned Comment is being written (WS-12.b). */
	pinDraft = $state<[number, number] | null>(null);
	/** A catalogue scene previewed on the stage without being added (WS-08.c). */
	previewUrl = $state<string | null>(null);
	/** What the answer on screen can put on the map: its place and located observations, validated by the server. */
	answerGeo = $state.raw<{ answerId: string; title: string; geojson: GeoJSON.FeatureCollection & { bbox?: number[] } } | null>(null);
	/** The map library could not load, for example while offline in the browser. */
	mapFailed = $state(false);
	retryLayer(id: string) {
		const f = { ...this.failedLayers };
		delete f[id];
		this.failedLayers = f;
		this.retryNonce++;
	}
}

export const stage = new StageState();
