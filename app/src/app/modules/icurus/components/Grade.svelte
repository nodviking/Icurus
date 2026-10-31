<script lang="ts">
	import GradeBadge from "./GradeBadge.svelte";
	import GradePopover from "./GradePopover.svelte";
	import type { Grade, GradeReasons } from "../api/types";

	/** A grade badge that opens its reasons in one interaction (R-7, DQ-5). */
	let { grade, reasons = null, load = null, size = "md", onevidence }: { grade: Grade | null; reasons?: GradeReasons | null; load?: (() => Promise<GradeReasons>) | null; size?: "sm" | "md" | "lg"; onevidence?: () => void } = $props();
	let anchor = $state<DOMRect | null>(null);
	let r = $state<GradeReasons | null>(null);
	async function open(e: MouseEvent) {
		e.stopPropagation();
		e.preventDefault();
		const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
		r = reasons ?? (load ? await load() : null);
		if (r) anchor = rect;
	}
</script>

<GradeBadge {grade} {size} onopen={grade && (reasons || load) ? open : undefined} />
{#if anchor && r && grade}
	<GradePopover {grade} reasons={r} {anchor} onclose={() => (anchor = null)} {onevidence} />
{/if}
