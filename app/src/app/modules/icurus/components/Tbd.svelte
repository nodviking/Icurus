<script lang="ts">
	/** A deliberately deferred feature (ICU-WF-001 §1.5): shows where it will go without deciding what it is. */
	let { label, note = "" }: { label: string; note?: string } = $props();
</script>

<div class="rounded-md border border-dashed border-check-muted p-3 text-xs text-muted-foreground">
	<span class="mr-1 font-semibold">[TBD]</span>{label}{#if note}<span class="block opacity-80">{note}</span>{/if}
</div>
