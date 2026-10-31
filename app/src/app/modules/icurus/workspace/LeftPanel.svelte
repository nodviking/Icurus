<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { nav } from "../nav/nav.svelte";
	import ResultsPanel from "./panels/ResultsPanel.svelte";
	import RegionsPanel from "./panels/RegionsPanel.svelte";
	import LayersPanel from "./panels/LayersPanel.svelte";
	import ToolsPanel from "./panels/ToolsPanel.svelte";
	import DataPanel from "./panels/DataPanel.svelte";
	import CataloguePanel from "./panels/CataloguePanel.svelte";

	/** A workspace panel shown in place of the sidebar's navigation (ICU-IA-001 §8.3); Back returns to it. */
	const left = $derived(nav.ws.left!);
	const titles: Record<string, string> = { results: "Results", layers: "Layers", regions: "Regions", catalogue: "Catalogue", data: "Data", tools: "Tools" };
</script>

<section class="icu-traffic flex h-full min-w-0 flex-col rounded-2xl border bg-sidebar" aria-label={titles[left]}>
	<div class="flex h-14 shrink-0 items-center gap-1 pr-2 pl-2" data-tauri-drag-region>
		<button class="flex items-center gap-1 rounded-md px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="Back (T)" aria-label="Back to the sidebar" onclick={() => nav.set({ left: null })}><Icon name="arrow-left" size={17} /></button>
		<h2 class="flex-1 text-[15px] font-medium">{titles[left]}</h2>
		<button class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="Close panel" aria-label="Close panel" onclick={() => nav.set({ left: null })}><Icon name="x" size={17} /></button>
	</div>
	<div class="min-h-0 flex-1">
		{#if left === "results"}
			<ResultsPanel />
		{:else if left === "regions"}
			<RegionsPanel />
		{:else if left === "layers"}
			<LayersPanel />
		{:else if left === "tools"}
			<ToolsPanel />
		{:else if left === "data"}
			<DataPanel />
		{:else if left === "catalogue"}
			<CataloguePanel />
		{/if}
	</div>
</section>
