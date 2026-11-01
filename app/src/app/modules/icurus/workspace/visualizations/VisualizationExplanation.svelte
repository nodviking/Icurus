<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import type { VisualSpec } from "../../api/types";

	let { spec }: { spec: VisualSpec } = $props();

	const interp = $derived(spec.interpretation);
	const prov = $derived(spec.provenance);
	let open = $state(true);
</script>

{#if interp}
	<div class="border-t border-border/50 bg-card/60 p-3 text-xs leading-relaxed">
		<div class="flex items-center justify-between pb-1.5">
			<span class="flex items-center gap-1.5 font-semibold text-foreground text-[13px]">
				<Icon name="info" size={13} class="text-primary" />
				Scientific Interpretation
			</span>
			<button
				type="button"
				class="text-[11px] text-muted-foreground hover:text-foreground"
				onclick={() => (open = !open)}>
				{open ? "Collapse" : "Expand"}
			</button>
		</div>

		{#if open}
			<div class="space-y-2 pt-1 text-muted-foreground">
				<!-- What this visualization shows -->
				<div>
					<p class="font-medium text-foreground text-[11px]">What this shows:</p>
					<p>{interp.what_it_shows}</p>
				</div>

				<!-- Key observation -->
				<div class="rounded-md border border-primary/20 bg-primary/5 p-2 text-foreground">
					<p class="font-semibold text-primary text-[11px]">Key Observation:</p>
					<p class="text-[12px]">{interp.key_observation}</p>
				</div>

				<!-- Scientific interpretation -->
				<div>
					<p class="font-medium text-foreground text-[11px]">Scientific Context & Analysis:</p>
					<p>{interp.scientific_interpretation}</p>
				</div>

				<!-- Numerical Metrics -->
				{#if interp.numerical_values && Object.keys(interp.numerical_values).length > 0}
					<div class="pt-1">
						<p class="font-medium text-foreground text-[11px]">Key Numerical Metrics:</p>
						<div class="mt-1 flex flex-wrap gap-2">
							{#each Object.entries(interp.numerical_values) as [key, val] (key)}
								<div class="rounded border border-border/60 bg-muted/40 px-2 py-0.5 text-[11px]">
									<span class="text-muted-foreground capitalize">{key.replace(/_/g, " ")}: </span>
									<span class="font-mono font-medium text-foreground">{typeof val === "number" ? val.toLocaleString() : String(val)}</span>
								</div>
							{/each}
						</div>
					</div>
				{/if}

				<!-- Limitations and Uncertainty -->
				{#if interp.limitations && interp.limitations.length > 0}
					<div class="pt-1">
						<p class="font-medium text-foreground text-[11px]">Limitations & Constraints:</p>
						<ul class="mt-0.5 list-disc space-y-0.5 pl-4 text-[11px] text-muted-foreground">
							{#each interp.limitations as lim, idx (idx)}
								<li>{lim}</li>
							{/each}
						</ul>
					</div>
				{/if}

				<!-- Provenance & Source -->
				{#if interp.provenance_note || prov}
					<div class="border-t border-border/30 pt-1.5 text-[11px] text-muted-foreground/80">
						{#if interp.provenance_note}
							<span>Data Provenance: {interp.provenance_note}</span>
						{:else if prov}
							<span>
								Sources: {prov.datasets.join(", ") || "Catalogue"} · Method: {prov.method}
								{#if prov.model} · Model: {prov.model}{/if}
								{#if prov.period} · {prov.period[0]} to {prov.period[1]}{/if}
							</span>
						{/if}
					</div>
				{/if}
			</div>
		{/if}
	</div>
{/if}

