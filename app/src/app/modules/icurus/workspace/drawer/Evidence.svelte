<script lang="ts">
	import Button from "../../components/Button.svelte";
	import CheckRow from "../../components/CheckRow.svelte";
	import { download } from "../../api/client";
	import type { ResultFull } from "../../api/types";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { area, date, share } from "../../format";
	import { getKernel } from "$fanwit/ui.svelte";

	/** WS-04 The Evidence card: Data, Method, Checks, Accounting, Models, Reproduce (ICU-VIS-001 §8.12). */
	let { r, exportBase = null }: { r: ResultFull; exportBase?: string | null } = $props();
	const exportUrl = (fmt: string) => (exportBase ? `${exportBase}?format=${fmt}` : `/projects/${current.id}/results/${r.id}/export?format=${fmt}`);
	const k = getKernel();
	const etab = $derived(nav.ws.etab ?? "data");
	let technical = $state(false);
	const ev = $derived(r.evidence);
	const attribution = $derived([...new Set(ev.licences.map((l) => l.attribution))].join(" "));
	const assumed = $derived(new Set(ev.method.assumptions.map((a) => a.field)));
	const citation = $derived(`${r.author?.name ?? "ICURUS"} (${r.created_at.slice(0, 4)}). ${r.title}, ${r.region?.name ?? ""}, version ${r.version}. ICURUS Result ${r.id}.`);
	const gradeRule = $derived.by(() => {
		const fails = r.checks.filter((c) => c.status === "fail" || c.status === "could_not_run").length;
		const warns = r.checks.filter((c) => c.status === "warn").length;
		return `${r.grade} because ${fails ? `${fails} check${fails > 1 ? "s" : ""} failed or could not run` : "no check fails"} and ${warns} warn, coverage ${share(r.values.coverage)}, explained by checks ${share(r.values.confounded_share)} of the before-checks value.`;
	});
	const pxRows = $derived([
		["After checks", r.values.after_checks_km2, r.values.pixels.unconfounded],
		...Object.entries(r.values.explained_by_check_km2).map(([c, v]) => [`Explained by ${c}`, v, null] as const),
		["Opposite change", r.values.opposite_km2, r.values.pixels.opposite],
		["Stable", r.values.stable_km2, r.values.pixels.stable],
		["No valid data", r.values.no_valid_data_km2, r.values.pixels.excluded]
	] as [string, number, number | null][]);
	const cc8 = $derived(r.checks.find((c) => c.id === "CC-8"));
</script>

{#if etab === "data"}
	<table class="w-full text-xs">
		<thead class="text-left text-muted-foreground"><tr><th class="py-1 font-medium">Collection</th><th class="font-medium">Identifier</th><th class="font-medium">Acquired</th><th class="font-medium">Sensor</th><th class="font-medium">Level and baseline</th><th class="font-medium">Cloud</th><th class="font-medium">Licence</th></tr></thead>
		<tbody>
			{#each ev.data as d (d.id)}
				<tr class="border-t">
					<td class="py-1"><a class="text-primary hover:underline" href="/methods/data/{d.collection}">{d.collection_title}</a>{#if d.role}<span class="block text-muted-foreground">{d.role}</span>{/if}</td>
					<td class="font-mono"><a class="hover:underline" target="_blank" rel="noreferrer" href="https://planetarycomputer.microsoft.com/api/stac/v1/collections/{d.collection}/items/{d.id}">{d.id}</a></td>
					<td>{d.datetime ? d.datetime.replace("T", " ").slice(0, 16) : d.date}</td>
					<td>{d.platform ?? ""}</td>
					<td>{d.level ?? ""}{d.baseline ? ` · ${d.baseline}` : ""}</td>
					<td>{d.cloud != null ? `${d.cloud.toFixed(1)} %` : ""}</td>
					<td>{d.licence}</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="mt-3 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Attribution</p>
	<p class="text-xs">{attribution}</p>
{:else if etab === "method"}
	<div class="mb-2 flex items-center gap-3">
		<div class="flex overflow-hidden rounded border text-xs"><button class="px-2 py-0.5 {!technical ? 'bg-brand-soft font-semibold' : ''}" onclick={() => (technical = false)}>Plain language</button><button class="border-l px-2 py-0.5 {technical ? 'bg-brand-soft font-semibold' : ''}" onclick={() => (technical = true)}>Technical</button></div>
		<button class="text-xs text-primary hover:underline" onclick={() => nav.set({ drawer: "pipeline" })}>Open in Pipeline drawer</button>
	</div>
	{#if technical}
		<table class="w-full text-xs">
			<tbody>
				{#each ev.method.steps as s (s.id)}<tr class="border-t"><td class="py-1 pr-2 font-mono">{s.id}</td><td class="pr-2 font-mono">{s.tool}</td><td class="pr-2">{s.title}</td><td class="font-mono text-muted-foreground">{JSON.stringify(s.params)}</td></tr>{/each}
			</tbody>
		</table>
	{:else}
		<ol class="list-decimal space-y-1 pl-5 text-sm">{#each ev.method.summary as line (line)}<li>{line}</li>{/each}</ol>
	{/if}
	{#if ev.method.assumptions.length}
		<p class="mt-3 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Assumed on your behalf</p>
		<ul class="text-xs">{#each ev.method.assumptions as a (a.field)}<li>{a.text} <span class="text-muted-foreground">(assumed by ICURUS{assumed.has(a.field) ? "" : ", changed"})</span></li>{/each}</ul>
	{/if}
	{#if ev.method.harmonisation.length || ev.method.notes.length}
		<p class="mt-3 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Corrections and resampling</p>
		<ul class="text-xs">{#each [...ev.method.harmonisation, ...ev.method.notes] as n (n)}<li>{n}</li>{/each}</ul>
	{/if}
{:else if etab === "checks"}
	<div class="grid gap-x-6 md:grid-cols-2">
		{#each r.checks as c (c.id)}
			<div class="flex items-center gap-2 border-b py-0.5">
				<div class="min-w-0 flex-1"><CheckRow check={c} /><p class="pb-1 pl-7 text-xs text-muted-foreground">{c.reason}</p></div>
				{#if ["CC-1", "CC-2", "CC-5", "CC-6"].includes(c.id) && c.status !== "not_applicable" && c.status !== "could_not_run"}<button class="text-xs text-primary hover:underline" onclick={() => nav.set({ mask: c.id.toLowerCase(), view: nav.ws.view === "globe" ? "map" : nav.ws.view })}>Mask</button>{/if}
			</div>
		{/each}
	</div>
	<p class="mt-2 text-xs text-muted-foreground">Thresholds as of engine {r.execution.engine} (provisional). Grade rule: {gradeRule} <a class="text-primary hover:underline" href="/methods#grades">The rule table</a></p>
{:else if etab === "accounting"}
	<table class="text-xs">
		<thead class="text-left text-muted-foreground"><tr><th class="pr-6 font-medium">Part</th><th class="pr-6 font-medium">Area (km²)</th><th class="font-medium">Pixels</th></tr></thead>
		<tbody>
			{#each pxRows as [label, km2, px] (label)}<tr class="border-t"><td class="py-0.5 pr-6">{label}</td><td class="pr-6 font-mono">{km2.toFixed(6)}</td><td class="font-mono">{px?.toLocaleString("en").replace(/,/g, " ") ?? ""}</td></tr>{/each}
			<tr class="border-t font-semibold"><td class="py-0.5 pr-6">Region (pixels)</td><td class="pr-6 font-mono">{r.values.region_km2.toFixed(6)}</td><td class="font-mono">{Object.values(r.values.pixels).reduce((a, b) => a + b, 0).toLocaleString("en").replace(/,/g, " ")}</td></tr>
			<tr><td class="py-0.5 pr-6 text-muted-foreground">Region (polygon, geodesic)</td><td class="pr-6 font-mono text-muted-foreground">{r.values.region_polygon_km2.toFixed(6)}</td><td></td></tr>
		</tbody>
	</table>
	<p class="mt-3 font-semibold">CC-8 reconciliation: {cc8?.status === "pass" ? "exact" : "failed"}</p>
	<p class="text-xs">Change + explained + opposite + stable + no valid data = Region, in pixels and in km².</p>
	<p class="text-xs text-muted-foreground">Pixel area from the grid's affine transform and the projection's areal scale, geodesic on WGS84. Boundary pixels count by their centre point.</p>
{:else if etab === "models"}
	{#if ev.models.used.length}
		{#each ev.models.used as m (m.name)}<p class="font-semibold">{m.name}</p><p class="text-xs text-muted-foreground">Version {m.version} · source: {m.source} · licence: {m.licence}</p>{/each}
	{:else}
		<p class="text-sm">No specialist model was used. Every step is deterministic code{ev.models.deterministic ? ", so a re-run gives identical numbers (R-10)" : ""}.</p>
	{/if}
	{#if ev.models.cc7}<div class="mt-2"><CheckRow check={ev.models.cc7} /></div>{/if}
{:else}
	<p class="text-sm">Pipeline version {ev.reproduce.pipeline} · engine {ev.reproduce.engine} · {ev.reproduce.step_hashes.length} step hashes and {ev.reproduce.data_versions.length} input identifiers recorded</p>
	<div class="mt-2 flex gap-2">
		<Button size="sm" onclick={() => download(exportUrl("pipeline"))}>Download Pipeline (JSON)</Button>
		<Button size="sm" onclick={() => download(exportUrl("python"))}>Download script (Python)</Button>
		<Button size="sm" onclick={async () => (await navigator.clipboard.writeText(citation), k.sys.notify.toast("Citation copied"))}>Copy citation</Button>
	</div>
	<p class="mt-3 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Cite this Result</p>
	<p class="text-sm">{citation}</p>
	<p class="mt-2 text-xs text-muted-foreground">The script reproduces the Result outside ICURUS with the same engine version (R-10). {date(r.created_at)}.</p>
	<p class="text-xs text-muted-foreground">After checks {area(r.values.after_checks_km2)} · grade {r.grade} (provisional)</p>
{/if}
