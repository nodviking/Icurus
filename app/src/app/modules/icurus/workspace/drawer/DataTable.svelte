<script lang="ts">
	import type { ResultFull } from "../../api/types";
	import { share } from "../../format";

	/** WS-05.f Data table: the Result's numbers as a table, in full precision. */
	let { r }: { r: ResultFull } = $props();
	const rows = $derived([
		["Before checks", r.values.before_checks_km2, "km²"],
		["After checks", r.values.after_checks_km2, "km²"],
		...Object.entries(r.values.explained_by_check_km2).map(([c, v]) => [`Explained by ${c}`, v, "km²"] as [string, number, string]),
		["Opposite change", r.values.opposite_km2, "km²"],
		["Stable", r.values.stable_km2, "km²"],
		["No valid data", r.values.no_valid_data_km2, "km²"],
		["Region (pixels)", r.values.region_km2, "km²"],
		["Coverage", r.values.coverage, "share"],
		["Explained share", r.values.confounded_share, "share"],
		["Mean index difference", r.values.mean_difference ?? NaN, ""]
	] as [string, number, string][]);
</script>

<div class="mb-2 text-xs text-muted-foreground">Table: partition of the {r.values.measure}</div>
<table class="text-xs">
	<tbody>
		{#each rows as [label, v, unit] (label)}<tr class="border-t"><td class="py-0.5 pr-8">{label}</td><td class="pr-2 text-right font-mono">{unit === "share" ? share(v) : Number.isFinite(v) ? v.toFixed(4) : "–"}</td><td class="text-muted-foreground">{unit === "share" ? "" : unit}</td></tr>{/each}
	</tbody>
</table>
