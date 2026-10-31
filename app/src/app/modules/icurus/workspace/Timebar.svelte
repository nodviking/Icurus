<script lang="ts">
	import type { ResultFull } from "../api/types";
	import { nav } from "../nav/nav.svelte";
	import { date } from "../format";

	/** The timebar (ICU-IA-001 §8.7): Period A and Period B, shown when a visible Result has two periods. */
	let { result }: { result: ResultFull } = $props();
	const a = $derived(nav.ws.a ?? result.outputs.slider?.before?.date ?? null);
	const b = $derived(nav.ws.b ?? result.outputs.slider?.after?.date ?? null);
	const years = $derived.by(() => {
		if (!a || !b) return [];
		const y0 = Number(a.slice(0, 4)) - 1, y1 = Number(b.slice(0, 4)) + 1;
		return Array.from({ length: y1 - y0 + 1 }, (_, i) => y0 + i);
	});
	const posOf = (d: string) => {
		if (!years.length) return 0;
		const t = new Date(d).getTime(), t0 = new Date(`${years[0]}-01-01`).getTime(), t1 = new Date(`${years.at(-1)}-12-31`).getTime();
		return ((t - t0) / (t1 - t0)) * 100;
	};
</script>

{#if a && b}
	<div class="flex h-[55px] shrink-0 items-center gap-4 border-t bg-card px-4 text-xs">
		<div><p class="text-[10px] text-muted-foreground">PERIOD A</p><span class="rounded-full border px-2">{date(a)}</span></div>
		<div><p class="text-[10px] text-muted-foreground">PERIOD B</p><span class="rounded-full border px-2">{date(b)}</span></div>
		<div class="relative h-6 flex-1" aria-hidden="true">
			<div class="absolute top-3 right-0 left-0 h-px bg-border"></div>
			{#each years as y (y)}<span class="absolute top-0 text-[9px] text-muted-foreground" style:left="{posOf(`${y}-01-01`)}%">{y}</span>{/each}
			<span class="absolute top-2 h-2 w-2 -translate-x-1 rounded-full bg-primary" style:left="{posOf(a)}%"></span>
			<span class="absolute top-2 h-2 w-2 -translate-x-1 rounded-full bg-primary" style:left="{posOf(b)}%"></span>
		</div>
		<button class="rounded border px-2 py-0.5 hover:bg-muted" onclick={() => nav.set({ view: "compare" })}>Compare</button>
	</div>
{/if}
