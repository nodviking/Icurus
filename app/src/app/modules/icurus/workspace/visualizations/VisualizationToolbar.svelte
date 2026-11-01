<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import type { VisualSpec } from "../../api/types";

	let {
		spec,
		is3D = false,
		can3D = false,
		showTable = false,
		ontoggle3D,
		ontoggleTable,
		onexportPng,
		onexportCsv,
		onshowMap
	}: {
		spec: VisualSpec;
		is3D?: boolean;
		can3D?: boolean;
		showTable?: boolean;
		ontoggle3D?: () => void;
		ontoggleTable?: () => void;
		onexportPng?: () => void;
		onexportCsv?: () => void;
		onshowMap?: (() => void) | null;
	} = $props();
</script>

<div class="flex items-center gap-1 text-[11px] text-muted-foreground">
	{#if can3D && ontoggle3D}
		<button
			type="button"
			class="flex items-center gap-1 rounded border px-2 py-0.5 {is3D ? 'border-primary bg-primary/10 text-primary font-medium' : 'border-border/60 hover:text-foreground'}"
			title="Toggle 2D / 3D scientific visualization"
			onclick={ontoggle3D}>
			<Icon name="cube" size={12} />
			{is3D ? "3D Active" : "View in 3D"}
		</button>
	{/if}

	{#if onshowMap}
		<button
			type="button"
			class="flex items-center gap-1 rounded border border-border/60 px-2 py-0.5 hover:bg-muted hover:text-foreground"
			title="Open in Geospatial Stage"
			onclick={onshowMap}>
			<Icon name="map" size={12} />
			Stage
		</button>
	{/if}

	{#if spec.table && ontoggleTable}
		<button
			type="button"
			class="flex items-center gap-1 rounded border border-border/60 px-2 py-0.5 hover:bg-muted hover:text-foreground {showTable ? 'bg-muted text-foreground' : ''}"
			title="Toggle numerical data table"
			onclick={ontoggleTable}>
			<Icon name="table" size={12} />
			{showTable ? "Hide data" : "Data"}
		</button>
	{/if}

	{#if spec.table && onexportCsv}
		<button
			type="button"
			class="rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground"
			title="Export raw numbers as CSV"
			onclick={onexportCsv}>
			CSV
		</button>
	{/if}

	{#if onexportPng}
		<button
			type="button"
			class="rounded px-1.5 py-0.5 hover:bg-muted hover:text-foreground"
			title="Export chart as PNG image"
			onclick={onexportPng}>
			PNG
		</button>
	{/if}
</div>

