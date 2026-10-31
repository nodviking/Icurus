import type { StyleSpecification } from "maplibre-gl";

/**
 * Basemaps and the terrain source. Both are public tile services with attribution; the Tauri CSP
 * allows their origins in img-src and connect-src.
 */
export const BASEMAPS = {
	imagery: {
		title: "Sentinel-2 cloudless 2021",
		tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg"],
		attribution: "Sentinel-2 cloudless by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2021)",
		maxzoom: 14
	},
	streets: {
		title: "OpenStreetMap",
		tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
		attribution: "© OpenStreetMap contributors",
		maxzoom: 19
	}
} as const;
export type BasemapId = keyof typeof BASEMAPS;

export const TERRAIN = {
	tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
	encoding: "terrarium" as const,
	attribution: "Terrain: Mapzen / AWS Terrain Tiles",
	maxzoom: 15
};

export function styleFor(id: BasemapId): StyleSpecification {
	const b = BASEMAPS[id];
	return {
		version: 8,
		projection: { type: "globe" },
		// a darker space and a dimmed basemap, so the Earth sits quietly in the dark app; details stay legible
		sky: { "sky-color": "#0A1220", "horizon-color": "#1A2740", "fog-color": "#0A1220", "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 0.75, 5, 0.75, 7, 0] },
		sources: {
			basemap: { type: "raster", tiles: [...b.tiles], tileSize: 256, attribution: b.attribution, maxzoom: b.maxzoom },
			dem: { type: "raster-dem", tiles: [...TERRAIN.tiles], tileSize: 256, encoding: TERRAIN.encoding, attribution: TERRAIN.attribution, maxzoom: TERRAIN.maxzoom }
		},
		layers: [
			{ id: "background", type: "background", paint: { "background-color": "#05070C" } },
			{ id: "basemap", type: "raster", source: "basemap", paint: { "raster-brightness-max": 0.82, "raster-contrast": 0.06, "raster-saturation": -0.08 } }
		]
	};
}

/** WebGL 2 is required for the globe and 3D (NF-7); otherwise the 2D fallback (SY-01.e). */
export function hasWebGL2(): boolean {
	try {
		return !!document.createElement("canvas").getContext("webgl2");
	} catch {
		return false;
	}
}
