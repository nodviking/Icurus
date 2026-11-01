<script lang="ts">
	import type { VisualSpec } from "../../api/types";
	import { chartOption } from "../thread/visual-option";
	import Surface3D from "./three/Surface3D.svelte";
	import Scatter3D from "./three/Scatter3D.svelte";
	import VisualizationLegend from "./VisualizationLegend.svelte";
	import VisualizationToolbar from "./VisualizationToolbar.svelte";
	import VisualizationExplanation from "./VisualizationExplanation.svelte";

	let {
		spec,
		image,
		failed = false,
		onretry,
		onmap = null
	}: {
		spec: VisualSpec;
		image?: string;
		failed?: boolean;
		onretry?: () => void;
		onmap?: (() => void) | null;
	} = $props();

	let el = $state<HTMLDivElement>();
	let chartInstance: any = null;
	let showTable = $state(false);

	const isExplicit3D = $derived(
		spec.type === "surface_3d" ||
		spec.type === "scatter_3d" ||
		spec.type === "terrain_3d" ||
		spec.render.client === "three"
	);

	const can3D = $derived(
		Boolean(
			isExplicit3D ||
			(spec.table && (spec.table.columns.includes("depth_km") || spec.table.columns.length > 5 || spec.type === "map_points"))
		)
	);

	let userToggled3D = $state<boolean | null>(null);
	const mode3D = $derived(userToggled3D !== null ? userToggled3D : isExplicit3D);

	const css = (name: string, fallback: string) =>
		typeof document === "undefined"
			? fallback
			: getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

	const option = $derived(
		!mode3D && spec.render.client === "echarts"
			? chartOption(spec, {
					primary: css("--primary", "#4f7cff"),
					muted: css("--muted-foreground", "#888"),
					border: css("--border", "#3333"),
					warm: css("--grade-d", "#d9534f"),
					cool: css("--primary", "#4f7cff")
				})
			: null
	);

	$effect(() => {
		if (!el || !option || mode3D) {
			if (chartInstance) {
				chartInstance.dispose();
				chartInstance = null;
			}
			return;
		}

		let gone = false;
		const ro = new ResizeObserver(() => chartInstance?.resize());

		void import("echarts").then((echarts) => {
			if (gone || !el) return;
			chartInstance = echarts.init(el, undefined, { renderer: "svg" });
			chartInstance.setOption(option);
			ro.observe(el);
		});

		return () => {
			gone = true;
			ro.disconnect();
			chartInstance?.dispose();
			chartInstance = null;
		};
	});

	function exportCsv() {
		if (!spec.table || !spec.table.rows.length) return;
		const cols = spec.table.columns.join(",");
		const rows = spec.table.rows.map((r: any) => r.map((c: any) => (typeof c === "string" && c.includes(",") ? `"${c}"` : c ?? "")).join(",")).join("\n");
		const csv = `${cols}\n${rows}`;
		const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
		const url = URL.createObjectURL(blob);
		const a = document.createElement("a");
		a.href = url;
		a.download = `${spec.title.replace(/[^a-z0-9]/gi, "_").toLowerCase()}_data.csv`;
		a.click();
		URL.revokeObjectURL(url);
	}

	function exportPng() {
		if (chartInstance) {
			const dataUrl = chartInstance.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#131518" });
			const a = document.createElement("a");
			a.href = dataUrl;
			a.download = `${spec.title.replace(/[^a-z0-9]/gi, "_").toLowerCase()}.png`;
			a.click();
		}
	}
</script>

<figure class="min-w-0 overflow-hidden rounded-lg border border-border/60 bg-card shadow-xs">
	<!-- Header & Toolbar -->
	<div class="flex flex-wrap items-center justify-between gap-2 border-b border-border/40 px-3 py-2 bg-muted/20">
		<div class="min-w-0 flex-1">
			<div class="flex items-center gap-2">
				<h4 class="font-semibold text-foreground text-sm truncate">{spec.title}</h4>
				<span class="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground uppercase font-mono tracking-wider">
					{mode3D ? "3D Model" : spec.type.replace(/_/g, " ")}
				</span>
			</div>
			{#if spec.caption}
				<p class="text-[11px] text-muted-foreground truncate">{spec.caption}</p>
			{/if}
		</div>

		<VisualizationToolbar
			{spec}
			is3D={Boolean(mode3D)}
			{can3D}
			{showTable}
			ontoggle3D={can3D ? () => (userToggled3D = !mode3D) : undefined}
			ontoggleTable={spec.table ? () => (showTable = !showTable) : undefined}
			onexportCsv={spec.table ? exportCsv : undefined}
			onexportPng={!mode3D && option ? exportPng : undefined}
			onshowMap={onmap} />
	</div>

	<!-- Main Visualization Body -->
	<div class="relative bg-[#131518] min-h-[280px]">
		{#if mode3D}
			{#if spec.type === "scatter_3d" || spec.three_d?.type === "scatter" || (spec.table && spec.table.columns.includes("depth_km"))}
				<Scatter3D {spec} height={340} />
			{:else}
				<Surface3D {spec} height={340} />
			{/if}
		{:else if option}
			<div bind:this={el} class="h-72 w-full" role="img" aria-label={spec.accessibility.summary}></div>
		{:else if image}
			<img src={image} alt={spec.accessibility.summary} class="w-full max-h-96 object-contain" />
		{:else if failed}
			<div class="flex h-40 flex-col items-center justify-center gap-2 p-4 text-center text-xs text-muted-foreground">
				<p>This visualization could not be drawn. The raw data remains intact in the table below.</p>
				{#if onretry}
					<button class="rounded border px-2 py-0.5 text-xs hover:bg-muted hover:text-foreground" onclick={onretry}>
						Retry Render
					</button>
				{/if}
			</div>
		{:else}
			<div class="h-72 animate-pulse bg-muted/40"></div>
		{/if}
	</div>

	<!-- Scientific Scale & Legend -->
	<VisualizationLegend {spec} />

	<!-- Data Table View -->
	{#if showTable && spec.table}
		<div class="max-h-60 overflow-auto border-t border-border/40">
			<table class="w-full text-left text-xs tabular-nums">
				<thead class="sticky top-0 bg-card text-muted-foreground border-b border-border/40">
					<tr>
						{#each spec.table.columns as c (c)}
							<th class="px-2.5 py-1.5 font-medium">{c}</th>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each spec.table.rows.slice(0, 500) as r, i (i)}
						<tr class="border-t border-border/20 hover:bg-muted/30">
							{#each r as v, j (j)}
								<td class="px-2.5 py-1 text-muted-foreground">
									{typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "—")}
								</td>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}

	<!-- Scientific Interpretation Card -->
	<VisualizationExplanation {spec} />
</figure>
