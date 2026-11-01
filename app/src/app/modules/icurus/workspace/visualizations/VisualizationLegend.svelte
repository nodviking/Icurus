<script lang="ts">
	import type { VisualSpec } from "../../api/types";

	let { spec }: { spec: VisualSpec } = $props();

	const interp = $derived(spec.interpretation);
	const unit = $derived(spec.units?.y || spec.units?.value || spec.three_d?.z_unit || "");
	const unitStr = $derived(unit && unit !== "no unit" && unit !== "1" ? ` (${unit})` : "");

	const scheme = $derived(
		(spec.encoding?.colour as { scheme?: string } | undefined)?.scheme ?? spec.three_d?.colormap ?? "batlow"
	);

	const minVal = $derived(interp?.numerical_values?.min ?? (spec.table?.rows?.length ? 0 : null));
	const maxVal = $derived(interp?.numerical_values?.max ?? null);
	const meanVal = $derived(interp?.numerical_values?.mean ?? null);
</script>

<div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 text-[11px] text-muted-foreground border-t border-border/40 bg-card/40">
	<div class="flex items-center gap-2">
		<span class="font-medium text-foreground text-[10px] uppercase tracking-wider">Scale{unitStr}:</span>
		<div class="flex items-center gap-1.5">
			{#if minVal !== null}<span class="font-mono text-[10px]">{typeof minVal === "number" ? minVal.toFixed(1) : minVal}</span>{/if}
			<div
				class="h-2 w-24 rounded-full border border-border/50"
				style:background={scheme === "vik"
					? "linear-gradient(to right, #001260, #eaebcc, #590007)"
					: "linear-gradient(to right, #051937, #008793, #a8eb12)"}>
			</div>
			{#if maxVal !== null}<span class="font-mono text-[10px]">{typeof maxVal === "number" ? maxVal.toFixed(1) : maxVal}</span>{/if}
		</div>
	</div>

	{#if interp?.numerical_values?.count}
		<span class="text-[10px]">Sample size: <strong class="text-foreground">{interp.numerical_values.count}</strong> records</span>
	{/if}
</div>

