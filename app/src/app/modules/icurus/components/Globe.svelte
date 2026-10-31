<script lang="ts">
	import "maplibre-gl/dist/maplibre-gl.css";
	import { onMount } from "svelte";
	import type { Map as MlMap } from "maplibre-gl";
	import Icon from "$fanwit/icons/Icon.svelte";
	import { styleFor } from "../workspace/stage/basemaps";

	/**
	 * A small, self-contained globe for public pages (the Landing preview, the sign-in page): the
	 * same imagery as the workspace, turning slowly until someone drags it, with Globe/Map and zoom
	 * controls (`controls`, off for a decorative globe). It does not touch the workspace stage.
	 */
	let { center = [78, 22] as [number, number], zoom = 1.4, controls = true }: { center?: [number, number]; zoom?: number; controls?: boolean } = $props();
	let el = $state<HTMLDivElement>();
	let map = $state.raw<MlMap | null>(null);
	let flat = $state(false);
	let spinning = true;

	onMount(() => {
		let disposed = false;
		let frame = 0;
		const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
		void import("maplibre-gl").then(({ default: ml }) => {
			if (disposed || !el) return;
			const m = new ml.Map({ container: el, style: styleFor("imagery"), center, zoom, attributionControl: { compact: true }, cooperativeGestures: false, scrollZoom: false, dragRotate: false, interactive: controls });
			map = m;
			const stop = () => (spinning = false);
			m.on("mousedown", stop);
			m.on("touchstart", stop);
			m.on("wheel", stop);
			const spin = () => {
				if (disposed) return;
				if (spinning && !reduce && m.isStyleLoaded()) {
					const c = m.getCenter();
					m.setCenter([c.lng + 0.04, c.lat]);
				}
				frame = requestAnimationFrame(spin);
			};
			frame = requestAnimationFrame(spin);
		});
		return () => {
			disposed = true;
			cancelAnimationFrame(frame);
			map?.remove();
		};
	});
	function project(globe: boolean) {
		flat = !globe;
		map?.setProjection({ type: globe ? "globe" : "mercator" });
	}
	const ctl = "flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 bg-black/55 text-white/85 backdrop-blur hover:bg-black/75 hover:text-white";
</script>

<div class="icurus-stage relative h-full w-full overflow-hidden bg-stage">
	<div bind:this={el} class="h-full w-full" aria-label={controls ? "Interactive globe" : undefined} role={controls ? "application" : "presentation"}></div>
	{#if controls}
	<div class="absolute top-3 left-3 flex rounded-lg border border-white/10 bg-black/55 p-0.5 text-[12px] backdrop-blur" role="group" aria-label="Projection">
		<button class="rounded-md px-2.5 py-1 {flat ? 'text-white/70 hover:text-white' : 'bg-white/15 text-white'}" aria-pressed={!flat} onclick={() => project(true)}>Globe</button>
		<button class="rounded-md px-2.5 py-1 {flat ? 'bg-white/15 text-white' : 'text-white/70 hover:text-white'}" aria-pressed={flat} onclick={() => project(false)}>Map</button>
	</div>
	<div class="absolute top-3 right-3 flex flex-col gap-1.5">
		<button class={ctl} aria-label="Zoom in" onclick={() => ((spinning = false), map?.zoomIn())}><Icon name="plus" size={15} /></button>
		<button class={ctl} aria-label="Zoom out" onclick={() => ((spinning = false), map?.zoomOut())}><Icon name="minus" size={15} /></button>
		<button class={ctl} aria-label="Reset view" onclick={() => ((spinning = true), map?.easeTo({ center, zoom }))}><Icon name="locate" size={15} /></button>
	</div>
	{/if}
</div>
