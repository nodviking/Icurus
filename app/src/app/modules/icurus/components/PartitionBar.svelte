<script lang="ts">
	import { area } from "../format";

	/**
	 * The partition of the measured change (R-6): After checks, Explained by checks (per check),
	 * No valid data. Segments are labelled under the bar; clicking one shows that part on the stage.
	 */
	let { values, onsegment, compact = false, highlight = null }: { values: { after_checks_km2: number; explained_by_check_km2: Record<string, number>; no_valid_data_km2: number }; onsegment?: (part: string) => void; compact?: boolean; highlight?: string | null } = $props();
	const parts = $derived.by(() => {
		const list = [{ id: "after", label: "After checks", km2: values.after_checks_km2, cls: "bg-primary" }];
		for (const [cid, km2] of Object.entries(values.explained_by_check_km2 ?? {})) if (km2 > 0) list.push({ id: cid.toLowerCase(), label: `Explained by ${cid}`, km2, cls: "bg-primary/45 bg-[repeating-linear-gradient(45deg,transparent_0_3px,rgb(255_255_255/0.5)_3px_5px)]" });
		list.push({ id: "cc-5", label: "No valid data", km2: values.no_valid_data_km2, cls: "bg-check-muted/40" });
		return list;
	});
	const total = $derived(parts.reduce((s, p) => s + p.km2, 0) || 1);
</script>

<div>
	<div class="flex h-3 w-full overflow-hidden rounded-sm border" role="img" aria-label={parts.map((p) => `${p.label} ${area(p.km2)}`).join(", ")}>
		{#each parts as p (p.id)}
			{#if p.km2 > 0}
				<button type="button" class="h-full {p.cls} {highlight && highlight !== p.id ? 'opacity-40' : ''}" style:width="{(p.km2 / total) * 100}%" title="{p.label}: {area(p.km2)}" aria-label="{p.label}: {area(p.km2)}" disabled={!onsegment} onclick={() => onsegment?.(p.id)}></button>
			{/if}
		{/each}
	</div>
	{#if !compact}
		<div class="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground">
			{#each parts as p (p.id)}<span>{p.label} {area(p.km2)}</span>{/each}
		</div>
	{/if}
</div>
