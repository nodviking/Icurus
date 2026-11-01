<script lang="ts">
	import { untrack } from "svelte";
	import { api } from "../../api/client";
	import type { Layer } from "../../api/types";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { CLASS_LEGENDS } from "../stage/legend";

	/** WS-07.a Layer selected: style is shared with the Project (IA-P7); range edits update the stage live. */
	let { layer }: { layer: Layer } = $props();
	let opacity = $state(untrack(() => layer.style.opacity ?? 0.9));
	$effect(() => {
		opacity = layer.style.opacity ?? 0.9;
	});
	let t: ReturnType<typeof setTimeout> | undefined;
	function setOpacity(v: number) {
		opacity = v;
		const l = data.layers?.find((x) => x.id === layer.id);
		if (l) l.style = { ...l.style, opacity: v };
		clearTimeout(t);
		if (current.canEdit) t = setTimeout(() => void api.patch(`/projects/${current.id}/layers/${layer.id}`, { style: { opacity: v } }), 400);
	}
	const from = $derived(layer.source.startsWith("result:") ? layer.source.slice(7) : null);
</script>

<div class="space-y-4 text-sm">
	<div>
		<p class="font-semibold">{layer.name.split(" · ")[0]}</p>
		{#if from}<button class="text-xs text-primary hover:underline" onclick={() => nav.set({ sel: { kind: "result", id: from } })}>From {layer.name.split(" · ")[1] ?? from}</button>{/if}
	</div>
	<div>
		<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Colour map</p>
		<p>{layer.style.type === "classes" ? "Classes" : layer.style.type === "diverging" ? "Diverging, red to blue" : "True colour"}</p>
	</div>
	{#if layer.style.range}
		<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Range</p><p>{layer.style.range[0].toFixed(2)} to {layer.style.range[1].toFixed(2)}</p></div>
	{/if}
	<div>
		<label for="op" class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Opacity</label>
		<input id="op" type="range" min="0" max="1" step="0.05" value={opacity} oninput={(e) => setOpacity(Number((e.target as HTMLInputElement).value))} class="w-full" disabled={!current.canEdit} />
	</div>
	{#if layer.style.type === "classes" && layer.style.map && CLASS_LEGENDS[layer.style.map]}
		<div>
			<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Legend</p>
			{#each CLASS_LEGENDS[layer.style.map] as [color, label] (label)}<p class="flex items-center gap-2"><span class="h-3 w-3 rounded-sm" style:background={color}></span>{label}</p>{/each}
		</div>
	{/if}
</div>
