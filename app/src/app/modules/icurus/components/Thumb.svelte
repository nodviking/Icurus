<script lang="ts">
	/** A Result thumbnail placeholder: a tinted, colour-mapped layer (ICU-WF-001 §1.5) until the image arrives. */
	let { src = null, width = null, height = 80, alt = "" }: { src?: string | null; width?: number | null; height?: number; alt?: string } = $props();
	let failed = $state(false);
</script>

{#if src && !failed}
	<img {src} {alt} loading="lazy" class="shrink-0 rounded bg-stage object-cover" style:width={width ? `${width}px` : "100%"} style:height="{height}px" onerror={() => (failed = true)} />
{:else}
	<div class="relative shrink-0 overflow-hidden rounded bg-stage" style:width={width ? `${width}px` : "100%"} style:height="{height}px" aria-hidden="true">
		<div class="absolute left-[20%] top-[22%] h-[56%] w-[60%] rounded-[50%] bg-primary/15"></div>
		<div class="absolute left-[38%] top-[38%] h-[24%] w-[28%] rounded-[50%] bg-primary/35"></div>
	</div>
{/if}
