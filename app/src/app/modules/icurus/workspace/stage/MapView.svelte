<script lang="ts">
	import "maplibre-gl/dist/maplibre-gl.css";
	import { onMount, untrack } from "svelte";
	import type { GeoJSONSource, Map as MlMap, MapMouseEvent } from "maplibre-gl";
	import { nav } from "../../nav/nav.svelte";
	import { styleFor, type BasemapId } from "./basemaps";
	import { stage } from "./stage-state.svelte";
	import { draw } from "./draw.svelte";
	import { data } from "../data.svelte";
	import { ui } from "../../ui.svelte";
	import { visibleLayers } from "../layers.svelte";
	import { current } from "../project.svelte";
	import { api } from "../../api/client";
	import type { Region } from "../../api/types";
	import { threads } from "../threads.svelte";
	import { comments } from "../comments/comments.svelte";

	/**
	 * The MapLibre stage. Globe and Map share one map (projection switch); 3D adds terrain and pitch.
	 * Overlays: Regions, place matches, the shape being drawn, visible Layers and check masks. The
	 * camera is written to `cam` with replace (IA-R3) and restored from it.
	 */
	let { basemap = "imagery", interactive = true, layerFilter = null, onready }: { basemap?: BasemapId; interactive?: boolean; layerFilter?: ((url: string) => boolean) | null; onready?: (m: MlMap) => void } = $props();
	let el = $state<HTMLDivElement>();
	let map = $state.raw<MlMap | null>(null);
	let styleVersion = $state(0);
	// isStyleLoaded() is false while any tile is still loading; this flag means "the style is ready"
	let styleReady = false;
	let writing: ReturnType<typeof setTimeout> | undefined;
	let lastCam = "";
	const DEFAULT_CAM = { lon: 79.0, lat: 22.0, zoom: 1.6, bearing: 0, pitch: 0 };
	const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

	onMount(() => {
		let disposed = false;
		void import("maplibre-gl").catch(() => {
			stage.mapFailed = true;
			return null;
		}).then((mod) => {
			if (!mod || disposed || !el) return;
			const ml = mod.default;
			stage.mapFailed = false;
			const cam = nav.ws.cam ?? DEFAULT_CAM;
			const m = new ml.Map({ container: el, style: styleFor(basemap), center: [cam.lon, cam.lat], zoom: cam.zoom, bearing: cam.bearing, pitch: cam.pitch, attributionControl: { compact: true }, maxPitch: 75, doubleClickZoom: false, interactive });
			map = m;
			if (interactive) stage.map = m;
			m.on("style.load", () => {
				styleReady = true;
				addOverlays(m);
				styleVersion++;
				applyView(nav.ws.view);
			});
			m.on("error", (e) => {
				const src = (e as unknown as { sourceId?: string }).sourceId;
				if (src?.startsWith("lay-")) stage.failedLayers = { ...stage.failedLayers, [src.slice(4)]: true };
			});
			if (!interactive) return;
			m.on("moveend", () => {
				clearTimeout(writing);
				writing = setTimeout(() => {
					const c = m.getCenter();
					const cam = { lon: c.lng, lat: c.lat, zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() };
					lastCam = [cam.lon.toFixed(4), cam.lat.toFixed(4), cam.zoom.toFixed(2)].join();
					void nav.set({ cam });
				}, 300);
			});
			m.on("click", onClick);
			m.on("dblclick", onDblClick);
			m.on("mousemove", (e) => {
				if (draw.active && draw.points.length) draw.hover = [e.lngLat.lng, e.lngLat.lat];
				if (ui.tool === "select" && !draw.active) {
					const hit = m.queryRenderedFeatures(e.point, { layers: ["regions-fill"] });
					m.getCanvas().style.cursor = hit.length ? "pointer" : "";
				} else if (draw.active) m.getCanvas().style.cursor = "crosshair";
			});
			onready?.(m);
		});
		return () => {
			disposed = true;
			clearTimeout(writing);
			if (interactive) stage.map = null;
			map?.remove();
			map = null;
		};
	});

	function addOverlays(m: MlMap) {
		const add = (id: string) => !m.getSource(id) && m.addSource(id, { type: "geojson", data: EMPTY });
		["regions", "candidates", "drawing", "pins"].forEach(add);
		m.addLayer({ id: "regions-fill", type: "fill", source: "regions", paint: { "fill-color": "#2e4a7a", "fill-opacity": ["case", ["boolean", ["get", "selected"], false], 0.12, 0.04] } });
		m.addLayer({ id: "regions-line", type: "line", source: "regions", paint: { "line-color": ["case", ["boolean", ["get", "selected"], false], "#ffffff", "#c7d3ea"], "line-width": ["case", ["boolean", ["get", "selected"], false], 2.5, 1.2], "line-dasharray": [3, 1.5] } });
		m.addLayer({ id: "candidates-line", type: "line", source: "candidates", paint: { "line-color": "#ffd34d", "line-width": 1.8 } });
		m.addLayer({ id: "drawing-fill", type: "fill", source: "drawing", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#ffd34d", "fill-opacity": 0.15 } });
		m.addLayer({ id: "drawing-line", type: "line", source: "drawing", paint: { "line-color": "#ffd34d", "line-width": 2 } });
		m.addLayer({ id: "drawing-pts", type: "circle", source: "drawing", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 4, "circle-color": "#ffd34d", "circle-stroke-color": "#000", "circle-stroke-width": 1 } });
		add("answer");
		m.addLayer({ id: "answer-fill", type: "fill", source: "answer", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#6C8CFF", "fill-opacity": 0.1 } });
		m.addLayer({ id: "answer-line", type: "line", source: "answer", filter: ["!=", ["geometry-type"], "Point"], paint: { "line-color": "#6C8CFF", "line-width": 2 } });
		m.addLayer({ id: "answer-points", type: "circle", source: "answer", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": ["interpolate", ["linear"], ["coalesce", ["to-number", ["get", "magnitude"], 0], 0], 0, 4, 8, 13], "circle-color": "#FFB454", "circle-opacity": 0.8, "circle-stroke-color": "#111318", "circle-stroke-width": 1 } });
		m.addLayer({ id: "pins-dot", type: "circle", source: "pins", paint: { "circle-radius": 9, "circle-color": "#2e4a7a", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } });
	}

	function applyView(view: string) {
		const m = map;
		if (!m || !styleReady) return;
		m.setProjection({ type: view === "globe" ? "globe" : "mercator" });
		if (view === "3d") {
			m.setTerrain({ source: "dem", exaggeration: 1.4 });
			if (m.getPitch() < 30) m.easeTo({ pitch: 60, duration: 600 });
		} else {
			m.setTerrain(null);
			if (m.getPitch() > 0 && interactive) m.easeTo({ pitch: 0, duration: 400 });
		}
	}

	// ---- drawing (WS-06.b): transient, the URL does not change until the Region is saved
	function onClick(e: MapMouseEvent) {
		const m = map!;
		const p: [number, number] = [e.lngLat.lng, e.lngLat.lat];
		if (draw.active) {
			if (draw.shape === "polygon" && draw.points.length >= 3) {
				const first = m.project(draw.points[0] as [number, number]);
				if (Math.hypot(first.x - e.point.x, first.y - e.point.y) < 10) return void finishDraw();
			}
			draw.points = [...draw.points, p];
			if (draw.shape !== "polygon" && draw.points.length === 2) void finishDraw();
			return;
		}
		if (ui.tool === "comment") {
			stage.pinDraft = p;
			return;
		}
		if (ui.tool === "select") {
			const pin = m.queryRenderedFeatures(e.point, { layers: ["pins-dot"] });
			if (pin.length) return void nav.set({ comment: String(pin[0].properties.id) });
			const hit = m.queryRenderedFeatures(e.point, { layers: ["regions-fill"] });
			if (hit.length) void nav.set({ sel: { kind: "region", id: String(hit[0].properties.id) } });
		}
	}
	function onDblClick(e: MapMouseEvent) {
		if (draw.active && draw.shape === "polygon") {
			e.preventDefault();
			void finishDraw();
		}
	}
	async function finishDraw() {
		draw.hover = null;
		const geom = draw.geometry();
		if (!geom) return;
		const n = (data.regions?.filter((r) => r.source === "drawn").length ?? 0) + 1;
		draw.cancel();
		ui.tool = "select";
		const r = await api.post<Region>(`/projects/${current.id}/regions`, { name: `Region ${n}`, geometry: geom, source: "drawn" });
		await data.loadRegions();
		const waiting = ui.drawFor;
		if (waiting) {
			// "I will draw it" (WS-02.d): planning resumes with the drawn Region
			ui.drawFor = null;
			await threads.choose(waiting, `drawn:${r.id}`);
			await nav.set({ sel: { kind: "region", id: r.id } });
			return;
		}
		await nav.set({ left: "regions", sel: { kind: "region", id: r.id } });
	}
	$effect(() => {
		const on = (e: KeyboardEvent) => {
			if (!draw.active) return;
			if (e.key === "Escape") (e.preventDefault(), e.stopPropagation(), draw.cancel(), (ui.tool = "select"));
			else if (e.key === "Backspace" && !(e.target instanceof HTMLInputElement)) (e.preventDefault(), draw.undo());
			else if (e.key === "Enter") (e.preventDefault(), finishDraw());
		};
		window.addEventListener("keydown", on, true);
		return () => window.removeEventListener("keydown", on, true);
	});
	$effect(() => {
		if (ui.tool === "draw" && !draw.active && current.canEdit) draw.start();
		if (ui.tool !== "draw" && draw.active) draw.cancel();
	});
	$effect(() => {
		if (draw.active && ui.tool !== "draw") ui.tool = "draw";
	});

	// ---- overlays from state
	$effect(() => {
		void styleVersion;
		const sel = nav.ws.sel;
		const src = map?.getSource("regions") as GeoJSONSource | undefined;
		src?.setData({ type: "FeatureCollection", features: (data.regions ?? []).map((r) => ({ type: "Feature", geometry: r.geometry, properties: { id: r.id, name: r.name, selected: sel?.kind === "region" && sel.id === r.id } })) });
	});
	// what the answer on screen found on Earth: one source, so a new answer replaces the last and none pile up
	let framedAnswer: string | null = null;
	$effect(() => {
		void styleVersion;
		const geo = stage.answerGeo;
		const src = map?.getSource("answer") as GeoJSONSource | undefined;
		src?.setData(geo?.geojson ?? EMPTY);
		if (!geo) framedAnswer = null;
		if (src && geo && interactive && framedAnswer !== geo.answerId && !nav.ws.sel) {
			framedAnswer = geo.answerId;
			fit(geo.geojson.features.map((f) => f.geometry));
		}
	});
	// numbered pins show open Comments on the stage (WS-12.b)
	$effect(() => {
		void styleVersion;
		const src = map?.getSource("pins") as GeoJSONSource | undefined;
		src?.setData({ type: "FeatureCollection", features: comments.pins().map((c) => ({ type: "Feature" as const, geometry: { type: "Point" as const, coordinates: [c.lon!, c.lat!] }, properties: { id: c.id } })) });
	});
	let markers: { remove(): void }[] = [];
	$effect(() => {
		void styleVersion;
		const m = map;
		const src = m?.getSource("candidates") as GeoJSONSource | undefined;
		src?.setData({ type: "FeatureCollection", features: stage.candidates.map((p) => ({ type: "Feature" as const, geometry: p.geometry, properties: {} })) });
		markers.forEach((x) => x.remove());
		markers = [];
		if (!m || !stage.candidates.length) return;
		void import("maplibre-gl").then(({ default: ml }) => {
			markers = stage.candidates.map((p, i) => {
				const dot = document.createElement("div");
				dot.className = "flex h-5 w-5 items-center justify-center rounded-full bg-primary text-[11px] font-bold text-primary-foreground ring-2 ring-white";
				dot.textContent = String(i + 1);
				return new ml.Marker({ element: dot }).setLngLat([p.lon, p.lat]).addTo(m);
			});
		});
		fit(stage.candidates.map((c) => c.geometry));
	});
	$effect(() => {
		void styleVersion;
		const ring = draw.active ? draw.ring() : [];
		const src = map?.getSource("drawing") as GeoJSONSource | undefined;
		const feats: GeoJSON.Feature[] = ring.map((c) => ({ type: "Feature", geometry: { type: "Point", coordinates: c }, properties: {} }));
		if (ring.length >= 3) feats.push({ type: "Feature", geometry: { type: "Polygon", coordinates: [[...ring, ring[0]]] }, properties: {} });
		else if (ring.length === 2) feats.push({ type: "Feature", geometry: { type: "LineString", coordinates: ring }, properties: {} });
		src?.setData({ type: "FeatureCollection", features: draw.shape === "polygon" ? feats : feats.filter((f) => f.geometry.type !== "Point" || draw.points.length < 2) });
	});

	// ---- raster layers: visible Layers, then the check mask of `mask=` on top (WS-03.c, WS-03.d)
	let rasterIds: string[] = [];
	$effect(() => {
		void styleVersion;
		void stage.retryNonce;
		const m = map;
		if (!m || !styleReady) return;
		const wanted: { id: string; url: string; opacity: number; pattern?: boolean }[] = [];
		const visible = visibleLayers();
		for (const l of [...visible].reverse()) {
			if (!l.url || (layerFilter && !layerFilter(l.url)) || stage.failedLayers[l.id]) continue;
			wanted.push({ id: l.id, url: data.tileUrl(l.url), opacity: l.style.opacity ?? 0.9 });
		}
		const mask = nav.ws.mask;
		const sel = nav.ws.sel;
		if (mask && sel?.kind === "result") {
			const r = data.full[sel.id];
			const masks = (r?.outputs.layers ?? []).filter((l) => l.kind === "mask" && (mask === "all" ? l.style.check !== "CC-5" : l.style.check?.toLowerCase() === mask));
			for (const l of masks) wanted.push({ id: `mask-${l.style.check}`, url: data.tileUrl(l.url), opacity: 0.85, pattern: true });
		}
		if (stage.previewUrl) wanted.push({ id: "preview", url: stage.previewUrl, opacity: 1 });
		const keep = new Set(wanted.map((w) => w.id));
		for (const id of rasterIds) {
			if (!keep.has(id)) {
				if (m.getLayer(`lay-${id}`)) m.removeLayer(`lay-${id}`);
				if (m.getSource(`lay-${id}`)) m.removeSource(`lay-${id}`);
			}
		}
		for (const w of wanted) {
			const sid = `lay-${w.id}`;
			const src = m.getSource(sid) as unknown as { tiles?: string[] } | undefined;
			if (src && src.tiles?.[0] !== w.url) (m.removeLayer(sid), m.removeSource(sid));
			if (!m.getSource(sid)) m.addSource(sid, { type: "raster", tiles: [w.url], tileSize: 256, maxzoom: 16 });
			if (!m.getLayer(sid)) m.addLayer({ id: sid, type: "raster", source: sid, paint: { "raster-opacity": w.opacity, "raster-resampling": "nearest" } }, "regions-fill");
			else m.setPaintProperty(sid, "raster-opacity", w.opacity);
			m.moveLayer(sid, "regions-fill");
		}
		rasterIds = wanted.map((w) => w.id);
	});

	// ---- frame the selection (DQ-3: a selected Result frames its Region) and follow `cam` changes
	function fit(geoms: GeoJSON.Geometry[]) {
		const m = map;
		if (!m) return;
		let [w, s, e, n] = [180, 90, -180, -90];
		const walk = (c: unknown): void => {
			if (Array.isArray(c) && typeof c[0] === "number") {
				w = Math.min(w, c[0] as number);
				e = Math.max(e, c[0] as number);
				s = Math.min(s, c[1] as number);
				n = Math.max(n, c[1] as number);
			} else if (Array.isArray(c)) c.forEach(walk);
		};
		geoms.forEach((g) => walk((g as { coordinates: unknown }).coordinates));
		if (w > e) return;
		m.fitBounds([w, s, e, n], { padding: 60, duration: 900, maxZoom: 14, pitch: nav.ws.view === "3d" ? 55 : 0 });
	}
	$effect(() => {
		const g = stage.flyTo;
		if (!g || !map || !interactive) return;
		stage.flyTo = null;
		fit([g]);
	});
	let framed = "";
	// on load, a camera in the URL wins (T17: resume where you were); later selections are framed
	let first = !!untrack(() => nav.ws.cam);
	$effect(() => {
		const sel = nav.ws.sel;
		void styleVersion;
		if (!map || !sel || !interactive) return;
		const key = `${sel.kind}:${sel.id}`;
		if (framed === key) return;
		let geom: GeoJSON.Geometry | null = null;
		if (sel.kind === "region") geom = data.region(sel.id)?.geometry ?? null;
		if (sel.kind === "result") {
			const r = data.full[sel.id] ?? null;
			geom = r?.region?.geometry ?? data.region(data.results?.find((x) => x.id === sel.id)?.region_id)?.geometry ?? null;
		}
		if (!geom) return;
		framed = key;
		if (first) {
			first = false;
			return;
		}
		fit([geom]);
	});
	$effect(() => {
		const c = nav.ws.cam;
		if (!map || !c || !interactive) return;
		const key = [c.lon.toFixed(4), c.lat.toFixed(4), c.zoom.toFixed(2)].join();
		if (key === lastCam) return;
		lastCam = key;
		map.jumpTo({ center: [c.lon, c.lat], zoom: c.zoom, bearing: c.bearing, pitch: c.pitch });
	});

	$effect(() => applyView(nav.ws.view));
	let shownBasemap: string = untrack(() => basemap);
	$effect(() => {
		const b = basemap;
		if (map && b !== shownBasemap) {
			shownBasemap = b;
			rasterIds = [];
			styleReady = false;
			map.setStyle(styleFor(b));
		}
	});
</script>

<!-- MapLibre makes its container position: relative, so it mounts inside an absolute wrapper -->
<div class="absolute inset-0"><div bind:this={el} class="h-full w-full" role="application" aria-label="Map of the Project. Use the canvas tools to select, draw, measure or comment."></div></div>
