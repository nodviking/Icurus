<script lang="ts">
	import Button from "../../components/Button.svelte";
	import ResultCard from "../../components/ResultCard.svelte";
	import type { Citation, MessageT } from "../../api/types";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";

	/**
	 * WS-02.i Answer with cited values; WS-02.j citation highlight. Every number is a citation to a
	 * Result field; hovering or focusing one shows the field's path and value, and highlights it.
	 */
	let { message }: { message: MessageT } = $props();
	const rid = $derived(message.data.result_id!);
	const result = $derived(data.results?.find((r) => r.id === rid));
	let open = $state<{ c: Citation; n: number; rect: DOMRect } | null>(null);
	const sentences = $derived(message.data.sentences ?? []);
	const numbered = $derived.by(() => {
		let n = 0;
		return sentences.map((s) => ({ ...s, cites: s.cites.map((c) => ({ c, n: ++n })) }));
	});
	function show(c: Citation, n: number, e: Event) {
		open = { c, n, rect: (e.currentTarget as HTMLElement).getBoundingClientRect() };
		data.highlight = c.path;
	}
	function hide() {
		open = null;
		data.highlight = null;
	}
	const checkOf = (path: string) => /^checks\.cc(\d)\./.exec(path)?.[1] ?? /explained_by_check_km2\.CC-(\d)/.exec(path)?.[1];
</script>

<div class="space-y-2 text-sm">
	<p class="leading-relaxed">
		{#each numbered as s, i (i)}
			{s.text}{#each s.cites as { c, n } (n)}<button class="mx-px align-super text-[10px] font-semibold text-primary hover:underline" aria-label="Source {n}: {c.label}" onmouseenter={(e) => show(c, n, e)} onfocus={(e) => show(c, n, e)} onmouseleave={hide} onblur={hide} onclick={(e) => show(c, n, e)}>[{n}]</button>{/each}{" "}
		{/each}
	</p>
	{#if result}<ResultCard {result} selected={nav.ws.sel?.kind === "result" && nav.ws.sel.id === rid} onselect={() => nav.set({ sel: { kind: "result", id: rid } })} draggable />{/if}
	<div class="flex flex-wrap gap-1.5">
		<Button size="sm" onclick={() => nav.set({ sel: { kind: "result", id: rid }, drawer: "evidence" })}>Open Evidence</Button>
		<Button size="sm" onclick={() => nav.set({ sel: { kind: "result", id: rid }, split: "paper" })} disabled={!current.canEdit} reason="Viewers can read and comment.">Add to Paper</Button>
		<Button size="sm" onclick={() => nav.set({ sel: { kind: "result", id: rid }, view: "compare" })}>Compare</Button>
		<Button size="sm" onclick={() => nav.set({ sel: { kind: "result", id: rid }, view: "3d" })}>3D</Button>
		<Button size="sm" onclick={() => nav.set({ sel: { kind: "result", id: rid }, drawer: "pipeline" })}>Show Pipeline</Button>
	</div>
</div>

{#if open}
	<div class="fixed z-50 w-72 rounded-md border bg-popover p-3 text-xs shadow-lg" style:left="{Math.min(open.rect.left, window.innerWidth - 300)}px" style:top="{open.rect.bottom + 4}px" role="tooltip">
		<p class="text-[10px] font-semibold tracking-wide text-muted-foreground uppercase">Source</p>
		<p class="font-medium">{open.c.label}</p>
		<p class="font-mono text-[10px] text-muted-foreground">result.{open.c.path} = {typeof open.c.value === "number" ? Number(open.c.value.toFixed(4)) : open.c.value}</p>
		<div class="mt-1 flex gap-3">
			{#if checkOf(open.c.path)}<button class="text-primary hover:underline" onmousedown={() => nav.set({ sel: { kind: "result", id: rid }, mask: `cc-${checkOf(open!.c.path)}`, view: "map" })}>Show on map</button>{/if}
			<button class="text-primary hover:underline" onmousedown={() => nav.set({ sel: { kind: "result", id: rid }, drawer: "evidence", etab: open!.c.path.startsWith("checks") ? "checks" : "accounting" })}>Open in Evidence</button>
		</div>
	</div>
{/if}
