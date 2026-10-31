<script lang="ts">
	import { asset } from "$app/paths";

	/** The ICURUS mark (Icon/ICURUSPNG.png, trimmed to static/icurus-mark.png), with the word beside it. */
	let { size = 20, label = false }: { size?: number; label?: boolean } = $props();
</script>

<span class="inline-flex items-center gap-2 font-semibold tracking-tight">
	<img src={asset("/icurus-mark.png")} alt="" width={Math.round(size * 1.44)} height={size} class="shrink-0 object-contain" style:height="{size}px" style:width="{Math.round(size * 1.44)}px" draggable="false" />
	{#if label}<span>ICURUS</span>{/if}
</span>
