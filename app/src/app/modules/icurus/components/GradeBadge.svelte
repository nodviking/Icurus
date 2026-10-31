<script lang="ts">
	import type { Grade } from "../api/types";

	/**
	 * The Trust grade, wherever a Result appears (R-7). Clicking it opens the same popover
	 * everywhere (DQ-5); pass `onopen` to make it a button.
	 */
	let { grade, size = "md", onopen }: { grade: Grade | null; size?: "sm" | "md" | "lg"; onopen?: (e: MouseEvent) => void } = $props();
	const sizes = { sm: "h-5 w-5 text-[11px]", md: "h-6 w-6 text-xs", lg: "h-10 w-10 text-lg" };
	const tone = { A: "border-grade-a text-grade-a", B: "border-grade-b text-grade-b", C: "border-grade-c text-grade-c", D: "border-grade-d text-grade-d" };
	const label = $derived(grade ? `Grade ${grade}, provisional. Show reasons` : "Not graded yet");
</script>

{#if onopen && grade}
	<button type="button" class="inline-flex shrink-0 items-center justify-center rounded border-[1.5px] font-bold {sizes[size]} {tone[grade]} hover:bg-muted" aria-label={label} title={label} onclick={onopen}>{grade}</button>
{:else}
	<span class="inline-flex shrink-0 items-center justify-center rounded border-[1.5px] font-bold {sizes[size]} {grade ? tone[grade] : 'border-dashed border-check-muted text-check-muted'}" aria-label={label} title={label}>{grade ?? "–"}</span>
{/if}
