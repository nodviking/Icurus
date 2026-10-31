<script lang="ts">
	import Button from "./Button.svelte";
	import GradeBadge from "./GradeBadge.svelte";
	import type { Grade, GradeReasons } from "../api/types";

	/**
	 * The same popover from every grade badge (DQ-5): meaning, why not A, what passed, Open Evidence
	 * and what would raise the grade. Labelled provisional while OQ-4 is open.
	 */
	let { grade, reasons, anchor, onclose, onevidence }: { grade: Grade; reasons: GradeReasons; anchor: DOMRect; onclose: () => void; onevidence?: () => void } = $props();
	const meaning = { A: "High confidence", B: "Usable with caveats", C: "Indicative only", D: "Not reliable" };
	let el = $state<HTMLDivElement>();
	const left = $derived(Math.max(8, Math.min(anchor.left - 280, window.innerWidth - 336)));
	const top = $derived(Math.min(anchor.bottom + 6, window.innerHeight - 380));
	$effect(() => {
		el?.focus();
		const away = (e: PointerEvent) => !el?.contains(e.target as Node) && onclose();
		const esc = (e: KeyboardEvent) => e.key === "Escape" && (e.stopPropagation(), onclose());
		setTimeout(() => window.addEventListener("pointerdown", away), 0);
		window.addEventListener("keydown", esc, true);
		return () => (window.removeEventListener("pointerdown", away), window.removeEventListener("keydown", esc, true));
	});
</script>

<div bind:this={el} tabindex="-1" role="dialog" aria-label="Grade {grade}: {meaning[grade]}" class="fixed z-50 w-[328px] rounded-lg border bg-popover p-4 text-sm shadow-lg outline-none" style:left="{left}px" style:top="{top}px">
	<div class="mb-3 flex items-center gap-3 border-b pb-3">
		<GradeBadge {grade} size="lg" />
		<div><p class="font-semibold">{meaning[grade]}</p><p class="text-xs text-muted-foreground">Provisional grade</p></div>
	</div>
	{#if reasons.why_not_a.length}
		<p class="mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Why not A</p>
		<ul class="mb-3 space-y-1">
			{#each reasons.why_not_a as r, i (i)}<li class="flex gap-1.5"><span class="shrink-0 font-medium">{r.check.startsWith("CC") ? r.check : ""}</span><span>{r.reason}</span></li>{/each}
		</ul>
	{/if}
	<p class="mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">What passed</p>
	<p class="mb-3">{reasons.passed.join(", ") || "Nothing passed outright."}{#if reasons.not_applicable.length}. Not applicable: {reasons.not_applicable.join(", ")}.{/if}</p>
	<div class="flex items-center gap-3">
		{#if onevidence}<Button size="sm" variant="primary" onclick={() => (onevidence(), onclose())}>Open Evidence</Button>{/if}
		<a href="/methods#grades" class="text-sm text-primary hover:underline">How grades work</a>
	</div>
	<p class="mt-3 text-xs text-muted-foreground">{reasons.to_reach_a}</p>
</div>
