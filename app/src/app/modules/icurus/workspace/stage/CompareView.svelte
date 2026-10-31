<script lang="ts">
	import "maplibre-gl/dist/maplibre-gl.css";
	import { onMount } from "svelte";
	import type { Map as MlMap } from "maplibre-gl";
	import { nav } from "../../nav/nav.svelte";
	import { data } from "../data.svelte";
	import { styleFor } from "./basemaps";
	import { stage } from "./stage-state.svelte";
	import type { ResultFull, ResultLayer } from "../../api/types";
	import { date } from "../../format";

	/**
	 * WS-03.e Compare Period A and Period B (and WS-03.h versions with `cmp`): two synchronised maps
	 * with a swipe handle. Left and Right move it by 10 %. Each side names its date and sensor.
	 */
	let { result }: { result: ResultFull } = $props();
	let left = $state<HTMLDivElement>();
	let right = $state<HTMLDivElement>();
	let pos = $state(0.5);
	let mode = $state<"rgb" | "difference" | "result">("rgb");
	let maps: MlMap[] = [];
	let ready = false;
	let other = $state<ResultFull | null>(null);
	$effect(() => {
		const c = nav.ws.cmp;
		other = null;
		if (c) void data.result(c).then((x) => (other = x));
	});
	const sides = $derived.by((): [ResultLayer | undefined, ResultLayer | undefined, string, string] => {
		if (other) {
			const pick = (r: ResultFull) => r.outputs.layers.find((l) => l.kind === "result");
			return [pick(other), pick(result), `Version ${other.version}`, `Version ${result.version}`];
		}
		const s = result.outputs.slider ?? {};
		const a = s.before, b = s.after;
		const sensor = (d?: string) => result.evidence.data.find((x) => x.date === d)?.platform ?? "";
		const la = `A · ${a?.date ? date(a.date) : ""} · ${sensor(a?.date)}`;
		const lb = `B · ${b?.date ? date(b.date) : ""} · ${sensor(b?.date)}`;
		if (mode === "difference") {
			const d = result.outputs.layers.find((l) => l.kind === "difference");
			return [a, d, la, "Index difference, after minus before"];
		}
		if (mode === "result") return [a, b, la, `${lb} · after checks`];
		return [a, b, la, lb];
	});
	const overlay = $derived(!other && mode === "result" ? result.outputs.layers.find((l) => l.kind === "result") : undefined);

	onMount(() => {
		let disposed = false;
		void import("maplibre-gl").then(({ default: ml }) => {
			if (disposed || !left || !right) return;
			const cam = nav.ws.cam;
			const opts = { style: styleFor(stage.basemap), attributionControl: false as const, center: (cam ? [cam.lon, cam.lat] : [79, 22]) as [number, number], zoom: cam?.zoom ?? 10 };
			const a = new ml.Map({ ...opts, container: left });
			const b = new ml.Map({ ...opts, container: right });
			maps = [a, b];
			let syncing = false;
			const sync = (from: MlMap, to: MlMap) => () => {
				if (syncing) return;
				syncing = true;
				to.jumpTo({ center: from.getCenter(), zoom: from.getZoom(), bearing: from.getBearing(), pitch: from.getPitch() });
				syncing = false;
			};
			a.on("move", sync(a, b));
			b.on("move", sync(b, a));
			const g = result.region?.geometry;
			const fit = () => {
				if (!g || cam) return;
				const coords = JSON.stringify(g).match(/-?\d+\.\d+/g)!.map(Number);
				const xs = coords.filter((_, i) => i % 2 === 0), ys = coords.filter((_, i) => i % 2 === 1);
				a.fitBounds([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], { padding: 40, duration: 0 });
			};
			let loaded = 0;
			for (const m of maps) m.on("load", () => ++loaded === 2 && ((ready = true), fit(), paint()));
		});
		return () => {
			disposed = true;
			maps.forEach((m) => m.remove());
			maps = [];
		};
	});

	function setRaster(m: MlMap, id: string, l?: ResultLayer) {
		if (m.getLayer(id)) m.removeLayer(id);
		if (m.getSource(id)) m.removeSource(id);
		if (!l) return;
		m.addSource(id, { type: "raster", tiles: [data.tileUrl(l.url)], tileSize: 256 });
		m.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": 0.95, "raster-resampling": "nearest" } });
	}
	function paint() {
		if (maps.length !== 2 || !ready) return;
		setRaster(maps[0], "side", sides[0]);
		setRaster(maps[1], "side", sides[1]);
		setRaster(maps[1], "over", overlay);
	}
	$effect(() => {
		void sides;
		void overlay;
		paint();
	});
	function key(e: KeyboardEvent) {
		if (e.key === "ArrowLeft") pos = Math.max(0, pos - 0.1);
		else if (e.key === "ArrowRight") pos = Math.min(1, pos + 0.1);
		else return;
		e.preventDefault();
	}
	function dragStart(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).parentElement!.getBoundingClientRect();
		const move = (ev: PointerEvent) => (pos = Math.min(1, Math.max(0, (ev.clientX - box.left) / box.width)));
		const up = () => (window.removeEventListener("pointermove", move), window.removeEventListener("pointerup", up));
		window.addEventListener("pointermove", move);
		window.addEventListener("pointerup", up);
	}
</script>

<div class="absolute inset-0">
	<div class="absolute inset-0"><div bind:this={right} class="h-full w-full"></div></div>
	<div class="absolute inset-0" style:clip-path="inset(0 {(1 - pos) * 100}% 0 0)"><div bind:this={left} class="h-full w-full"></div></div>
	<!-- the handle is the keyboard target: Left and Right move it by 10 % (drag is the pointer shortcut) -->
	<div class="absolute top-0 bottom-0 z-10 w-0" style:left="{pos * 100}%">
		<button class="absolute top-1/2 -left-3 h-10 w-6 -translate-y-1/2 cursor-ew-resize rounded border bg-card shadow" aria-label="Compare handle, {Math.round(pos * 100)} %. Use Left and Right to move it." onpointerdown={dragStart} onkeydown={key}>⇔</button>
		<div class="pointer-events-none h-full w-0.5 -translate-x-1/2 bg-white shadow"></div>
	</div>
	<span class="absolute bottom-14 left-3 z-10 rounded border bg-card px-2 py-0.5 text-xs">{sides[2]}</span>
	<span class="absolute right-3 bottom-16 z-10 rounded border bg-card px-2 py-0.5 text-xs">{sides[3]}</span>
	{#if !other}
		<div class="absolute top-12 left-1/2 z-10 flex -translate-x-1/2 overflow-hidden rounded-md border bg-card text-xs shadow-sm" role="group" aria-label="Compare layers">
			{#each [["rgb", "True colour"], ["difference", "Index difference"], ["result", "After-checks change"]] as [id, label], i (id)}
				<button class="px-2.5 py-1 {i ? 'border-l' : ''} {mode === id ? 'bg-brand-soft font-semibold text-primary' : 'hover:bg-muted'}" aria-pressed={mode === id} onclick={() => (mode = id as typeof mode)}>{label}</button>
			{/each}
		</div>
	{:else}
		<button class="absolute top-12 left-1/2 z-10 -translate-x-1/2 rounded-md border bg-card px-2.5 py-1 text-xs shadow-sm" onclick={() => nav.set({ cmp: null })}>Stop comparing versions</button>
	{/if}
</div>
