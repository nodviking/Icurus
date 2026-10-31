<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import Banner from "../../components/Banner.svelte";
	import Tbd from "../../components/Tbd.svelte";
	import MapView from "./MapView.svelte";
	import CompareView from "./CompareView.svelte";
	import Legend from "./Legend.svelte";
	import PinPopover from "../comments/PinPopover.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ui, type CanvasTool } from "../../ui.svelte";
	import { current } from "../project.svelte";
	import { stage } from "./stage-state.svelte";
	import { hasWebGL2 } from "./basemaps";
	import type { StageView } from "../../nav/url";

	/**
	 * The stage (ICU-IA-001 §8.4) with its view switcher and canvas tools. `compact` is the map shown
	 * inside the chat: the same live map with fewer controls and a button to open it in the right pane.
	 */
	let { compact = false }: { compact?: boolean } = $props();
	const views: [StageView, string][] = [
		["globe", "Globe"],
		["map", "Map"],
		["compare", "Compare"],
		["3d", "3D"]
	];
	const tools: [CanvasTool, string][] = [
		["select", "Select"],
		["draw", "Draw"],
		["measure", "Measure"],
		["comment", "Comment"]
	];
	const webgl = hasWebGL2();
	const view = $derived(nav.ws.view);
	const compareResult = $derived.by(() => {
		const sel = nav.ws.sel;
		const r = sel?.kind === "result" ? data.full[sel.id] : null;
		return r?.status === "complete" ? r : null;
	});
	// said plainly when there is nothing real to draw, rather than an unexplained empty globe
	const nothing = $derived(!compact && view !== "compare" && !nav.ws.sel && !stage.answerGeo && !data.regions?.length && !nav.ws.layers?.length);
	const ctl = "rounded-lg border border-white/10 bg-background/85 shadow-md backdrop-blur";
	const btn = "flex h-9 w-9 items-center justify-center text-muted-foreground hover:text-foreground";
</script>

<div class="icurus-stage relative h-full w-full overflow-hidden bg-stage">
	{#if !webgl}
		<div class="flex h-full items-center justify-center p-8"><Banner kind="warn">3D needs WebGL 2, which this browser or device does not offer. The 2D map is shown instead.</Banner></div>
	{:else if view === "chart"}
		<div class="flex h-full items-center justify-center p-8"><Tbd label="Chart view (WS-03.g) needs a time-series Result." note="Time series (T-15) is not in this release's plans yet." /></div>
	{:else if view === "compare" && compareResult && !compact}
		<CompareView result={compareResult} />
	{:else}
		{#if view === "compare" && !compact}<div class="absolute top-14 left-1/2 z-10 -translate-x-1/2"><Banner>Select a complete Result to compare its two periods.</Banner></div>{/if}
		<MapView basemap={stage.basemap} />
	{/if}
	{#if stage.mapFailed}
		<div class="absolute inset-x-3 top-14 z-20"><Banner kind="error">The map could not load. Check the connection and reopen this pane.</Banner></div>
	{:else if nothing}
		<p class="{ctl} absolute top-14 left-3 z-10 max-w-[280px] px-3 py-2 text-xs text-muted-foreground">Nothing to show here yet. Ask about a place, draw a Region, or select a Result; only what the data shows appears on the map.</p>
	{/if}
	{#if stage.legend}<Legend onclose={() => (stage.legend = false)} />{/if}
	<PinPopover />

	{#if current.project?.demo && !compact}
		<span class="{ctl} absolute top-14 left-3 z-10 px-2 py-1 text-[11px] text-muted-foreground" title="Values are real computations on stored demo inputs, and are marked “Demo data”.">Demo data</span>
	{/if}

	{#if !compact}
		<div class="{ctl} absolute top-3 left-3 z-10 flex p-0.5 text-[13px]" role="group" aria-label="Stage view">
			{#each views as [id, label], i (id)}
				<button class="rounded-md px-2.5 py-1 {view === id ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground hover:text-foreground'}" aria-pressed={view === id} title="{label} ({i + 1})" onclick={() => nav.set({ view: id })}>{label}</button>
			{/each}
		</div>
		<div class="{ctl} absolute bottom-3 left-1/2 z-10 flex -translate-x-1/2 p-0.5 text-[13px]" role="toolbar" aria-label="Canvas tools">
			{#each tools as [id, label] (id)}
				<button class="rounded-md px-2.5 py-1 {ui.tool === id ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}" aria-pressed={ui.tool === id} onclick={() => (ui.tool = id)} disabled={id === "draw" && !current.canEdit} title={id === "draw" && !current.canEdit ? "Viewers can read and comment" : label}>{label}</button>
			{/each}
		</div>
	{/if}
	<div class="absolute top-3 right-3 z-10 flex flex-col gap-2">
		{#if compact}
			<button class="{ctl} {btn}" title="Open in the side pane (M)" aria-label="Open map in the side pane" onclick={() => nav.set({ map: true })}><Icon name="maximize-2" size={16} /></button>
		{/if}
		<button class="{ctl} {btn}" title="Switch basemap" aria-label="Basemap" onclick={() => (stage.basemap = stage.basemap === "imagery" ? "streets" : "imagery")}><Icon name="layers" size={16} /></button>
		<button class="{ctl} {btn} {stage.legend ? 'text-primary' : ''}" title="Legend" aria-label="Legend" aria-pressed={stage.legend} onclick={() => (stage.legend = !stage.legend)}><Icon name="list" size={16} /></button>
		<div class="{ctl} flex flex-col">
			<button class={btn} aria-label="Zoom in" onclick={() => stage.map?.zoomIn()}><Icon name="plus" size={16} /></button>
			<span class="mx-2 h-px bg-border"></span>
			<button class={btn} aria-label="Zoom out" onclick={() => stage.map?.zoomOut()}><Icon name="minus" size={16} /></button>
		</div>
	</div>
</div>
