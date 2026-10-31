<script lang="ts">
	import { nav } from "../../nav/nav.svelte";
	import { data } from "../data.svelte";
	import { visibleLayers } from "../layers.svelte";
	import { CLASS_LEGENDS } from "./legend";
	import { area } from "../../format";

	/** The stage legend: names the layer "after checks" and offers "Show what checks explain" (WS-03.a, WS-03.c). */
	let { onclose }: { onclose: () => void } = $props();
	const sel = $derived(nav.ws.sel);
	const r = $derived(sel?.kind === "result" ? data.full[sel.id] : null);
	const layers = $derived(visibleLayers());
	const rules: Record<string, string> = {
		"cc-1": "Cloud, cloud shadow or cirrus on either date, widened by 3 pixels.",
		"cc-2": "On slopes over 10°: low sun on either date (cos i < 0.15), or a sun-angle change of 0.15 or more; or in terrain shadow.",
		"cc-6": "Snow or ice on either date (classification, or NDSI above 0.4).",
		"cc-5": "No valid reading on one of the dates."
	};
</script>

<div class="absolute bottom-14 left-3 z-20 w-72 rounded-lg border border-white/10 bg-background/90 p-3 text-xs shadow-lg backdrop-blur">
	<div class="mb-2 flex items-center"><p class="flex-1 font-semibold">Legend</p><button class="text-muted-foreground hover:text-foreground" aria-label="Close legend" onclick={onclose}>✕</button></div>
	{#each layers as l (l.id)}
		<p class="mb-1 font-medium">{l.name.split(" · ")[0]}</p>
		{#each CLASS_LEGENDS[l.style.map ?? ""] ?? [] as [color, label] (label)}<p class="flex items-center gap-2"><span class="h-2.5 w-2.5 rounded-sm" style:background={color}></span>{label}</p>{/each}
	{:else}
		<p class="text-muted-foreground">Only the basemap is shown.</p>
	{/each}
	{#if r?.status === "complete"}
		<div class="mt-2 border-t pt-2">
			<label class="flex items-center gap-2"><input type="checkbox" checked={nav.ws.mask === "all"} onchange={(e) => nav.set({ mask: (e.target as HTMLInputElement).checked ? "all" : null })} />Show what checks explain</label>
			{#if nav.ws.mask}
				<ul class="mt-1 space-y-0.5 pl-5">
					<li>After checks {area(r.values.after_checks_km2)}</li>
					{#each Object.entries(r.values.explained_by_check_km2) as [c, v] (c)}<li>Explained by {c} {area(v)}</li>{/each}
					<li class="text-muted-foreground">Together: before checks {area(r.values.before_checks_km2)}</li>
				</ul>
				{#if nav.ws.mask !== "all" && rules[nav.ws.mask]}<p class="mt-1 text-muted-foreground">{nav.ws.mask.toUpperCase()} flags a pixel when: {rules[nav.ws.mask]}</p>{/if}
				<p class="mt-1 text-muted-foreground">Masks are drawn in yellow over the Result.</p>
			{/if}
		</div>
	{/if}
</div>
