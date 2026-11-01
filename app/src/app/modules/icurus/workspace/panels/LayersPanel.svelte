<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { setVisible, toggleLayer, visibleLayers } from "../layers.svelte";
	import { stage } from "../stage/stage-state.svelte";

	/** WS-07.a Layers: on the stage (draw order, top first) and available. Visibility is personal (`layers=`). */
	const shown = $derived(visibleLayers());
	const shownIds = $derived(new Set(shown.map((l) => l.id)));
	const available = $derived((data.layers ?? []).filter((l) => !shownIds.has(l.id)));
	const selId = $derived(nav.ws.sel?.kind === "layer" ? nav.ws.sel.id : null);
	let dragging = $state<string | null>(null);
	function drop(target: string) {
		if (!dragging || dragging === target) return;
		const ids = shown.map((l) => l.id).filter((x) => x !== dragging);
		ids.splice(ids.indexOf(target), 0, dragging);
		dragging = null;
		void setVisible(ids);
	}
	function move(id: string, by: number) {
		const ids = shown.map((l) => l.id);
		const i = ids.indexOf(id);
		const j = Math.max(0, Math.min(ids.length - 1, i + by));
		[ids[i], ids[j]] = [ids[j], ids[i]];
		void setVisible(ids);
	}
</script>

{#snippet row(l: (typeof shown)[number], on: boolean)}
	<div
		class="group flex items-center gap-2 border-b py-1.5 pl-1 {selId === l.id ? 'bg-brand-soft' : 'hover:bg-muted'}"
		role="listitem"
		draggable={on}
		ondragstart={() => (dragging = l.id)}
		ondragover={(e) => on && e.preventDefault()}
		ondrop={() => drop(l.id)}>
		<input type="checkbox" checked={on} aria-label="Show {l.name}" onchange={() => toggleLayer(l.id)} />
		<button class="min-w-0 flex-1 text-left" onclick={() => nav.set({ sel: { kind: "layer", id: l.id } })}>
			<span class="block truncate text-sm">{l.name.split(" · ")[0]}</span>
			<span class="block truncate text-xs text-muted-foreground">{l.name.split(" · ")[1] ?? l.kind}{stage.failedLayers[l.id] ? " · Tiles failed to load" : ""}</span>
		</button>
		{#if stage.failedLayers[l.id]}<button class="text-xs text-primary hover:underline" onclick={() => stage.retryLayer(l.id)}>Retry</button>{/if}
		{#if on}
			<!-- keyboard equivalent of drag-to-reorder -->
			<button class="rounded p-0.5 opacity-0 group-hover:opacity-100 focus:opacity-100" aria-label="Move {l.name} up" onclick={() => move(l.id, -1)}><Icon name="chevron-up" size={12} /></button>
			<button class="rounded p-0.5 opacity-0 group-hover:opacity-100 focus:opacity-100" aria-label="Move {l.name} down" onclick={() => move(l.id, 1)}><Icon name="chevron-down" size={12} /></button>
		{/if}
	</div>
{/snippet}

<div class="h-full overflow-y-auto px-4 pb-4" role="list">
	{#if data.layers === null}
		<Skeleton rows={4} height={34} />
	{:else}
		<p class="mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">On the stage</p>
		{#each shown as l (l.id)}{@render row(l, true)}{:else}<p class="mb-2 text-sm text-muted-foreground">Nothing but the basemap.</p>{/each}
		<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Available</p>
		{#each available as l (l.id)}{@render row(l, false)}{:else}<p class="text-sm text-muted-foreground">Result layers appear here after a run.</p>{/each}
		<button class="mt-3 text-sm text-primary hover:underline" onclick={() => nav.set({ left: "catalogue" })}>Add from Catalogue</button>
	{/if}
</div>
