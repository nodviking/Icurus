<script lang="ts">
	/** Skeleton rows in the shape of the content (ICU-IA-001 §15): never a full-page spinner. */
	let { rows = 4, height = 30, gap = 12 }: { rows?: number; height?: number; gap?: number } = $props();
</script>

<div class="flex flex-col" style:gap="{gap}px" aria-busy="true" aria-label="Loading">
	{#each { length: rows } as _, i (i)}
		<div class="animate-pulse rounded bg-muted" style:height="{height}px"></div>
	{/each}
</div>
