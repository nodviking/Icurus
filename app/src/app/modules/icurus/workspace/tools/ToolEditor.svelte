<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import Dialog from "../../components/Dialog.svelte";
	import Field from "../../components/Field.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { api, ApiError } from "../../api/client";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";

	/**
	 * WS-10.b to WS-10.g The formula Tool editor: inputs mapped to sensor bands, constants, the
	 * expression (parsed as you type, never executed; R-13), output, a preview that is not a
	 * Result, Benchmarks, and sharing once a Benchmark passes on the current engine (R-12).
	 */
	let { toolId }: { toolId: string } = $props();
	const k = getKernel();
	interface Input {
		alias: string;
		s2: string;
		landsat: string;
		kind: string;
	}
	interface Case {
		type: "scalar" | "statistic" | "builtin";
		region_id: string;
		date: string;
		expected: number | null;
		tolerance: number | null;
		tolerance_kind?: string;
		percentile?: number;
		builtin?: string;
		source: string;
	}
	interface Tool {
		id: string;
		name: string;
		description: string;
		inputs: Input[];
		constants: Record<string, number>;
		expression: string;
		output: { type: string; unit: string; range: [number, number] };
		scope: string;
		status: string;
		benchmarks: Case[];
		benchmark_result: { status?: string; engine?: string; ran_at?: string; tool_version?: number; cases?: { status: string; got?: number; expected?: number; gap?: number; scene_date?: string; message?: string }[] };
		author: { id: string; name: string };
		version: number;
		engine: string;
		validation?: { ok: boolean; uses?: string[]; range?: [number, number] | null; error?: { message: string; position: number | null; suggestion: string | null } };
	}
	let t = $state<Tool | null>(null);
	let tab = $state<"definition" | "benchmarks">(nav.url.hash === "#benchmarks" ? "benchmarks" : "definition");
	let validation = $state<Tool["validation"] | null>(null);
	let constName = $state("");
	let constValue = $state(0);
	let previewRegion = $state("");
	let previewDate = $state("2024-10-28");
	let preview = $state<{ scene_date: string; mean: number | null; p10: number | null; p90: number | null; valid_pixels: number; out_of_range: number; note: string } | null>(null);
	let previewing = $state(false);
	let saving = $state(false);
	let shareOpen = $state(false);
	let library = $state(false);
	let error = $state<string | null>(null);
	const mine = $derived(t?.author.id === session.user?.id);
	const S2 = ["B02", "B03", "B04", "B08", "B11", "B12"];
	const L = ["blue", "green", "red", "nir08", "swir16", "swir22"];

	async function load() {
		if (!current.id) return;
		try {
			t = await api.get<Tool>(`/projects/${current.id}/tools/${toolId}`);
			validation = t.validation ?? null;
			previewRegion ||= data.regions?.[0]?.id ?? "";
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		}
	}
	$effect(() => {
		if (current.id) void load();
	});
	let vt: ReturnType<typeof setTimeout> | undefined;
	function revalidate() {
		clearTimeout(vt);
		vt = setTimeout(async () => {
			if (!t) return;
			validation = await api.post(`/projects/${current.id}/tools/validate`, { name: t.name, inputs: t.inputs, constants: t.constants, expression: t.expression, output: t.output });
		}, 250);
	}
	async function save(quiet = false) {
		if (!t) return;
		saving = true;
		try {
			const r = await api.put<Tool>(`/projects/${current.id}/tools/${t.id}`, { name: t.name, description: t.description, inputs: t.inputs, constants: t.constants, expression: t.expression, output: t.output, benchmarks: t.benchmarks });
			t = { ...r };
			validation = r.validation ?? validation;
			if (!quiet) k.sys.notify.toast("Saved", "success");
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			saving = false;
		}
	}
	async function runPreview() {
		await save(true);
		previewing = true;
		error = null;
		try {
			preview = await api.post(`/projects/${current.id}/tools/${toolId}/preview`, { region_id: previewRegion, date: previewDate });
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			previewing = false;
		}
	}
	async function runBenchmark() {
		await save(true);
		try {
			await api.post(`/projects/${current.id}/tools/${toolId}/benchmark`);
			await load();
			const poll = setInterval(async () => {
				await load();
				if (t?.benchmark_result.status !== "running") clearInterval(poll);
			}, 2500);
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		}
	}
	async function share() {
		try {
			t = await api.post<Tool>(`/projects/${current.id}/tools/${toolId}/share`, { library });
			shareOpen = false;
			k.sys.notify.toast("Shared with the Project", "success");
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		}
	}
	const canShare = $derived(!!t && t.benchmark_result.status === "passed" && t.benchmark_result.engine === t.engine && t.benchmark_result.tool_version === t.version);
	function fix() {
		if (!t || !validation?.error?.suggestion || validation.error.position == null) return;
		const m = /^[A-Za-z_]\w*/.exec(t.expression.slice(validation.error.position));
		if (m) t.expression = t.expression.slice(0, validation.error.position) + validation.error.suggestion + t.expression.slice(validation.error.position + m[0].length);
		revalidate();
	}
</script>

<div class="min-h-0 flex-1 overflow-y-auto bg-background">
	{#if !t && error}
		<div class="p-6"><p class="text-destructive">{error}</p><a class="text-sm text-primary hover:underline" href="/projects/{current.id}?left=tools">Back to Tools</a></div>
	{:else if !t}
		<div class="p-6"><Skeleton rows={6} height={28} /></div>
	{:else}
		<div class="mx-auto max-w-[900px] px-6 py-5">
			<a class="text-sm text-primary hover:underline" href="/projects/{current.id}?left=tools">‹ Tools</a>
			<div class="mt-1 mb-3 flex items-center gap-3">
				<h1 class="flex-1 text-2xl font-semibold">{t.name}</h1>
				<span class="rounded-full border px-2 text-xs">{t.status}</span>
				{#if mine}<Button size="sm" onclick={() => save()} disabled={saving}>Save draft</Button><Button size="sm" variant="primary" disabled={!canShare || t.scope === "project"} reason={t.scope === "project" ? "Already shared with the Project." : "Run and pass a Benchmark on the current engine first (R-12)."} onclick={() => (shareOpen = true)}>Share with Project</Button>{/if}
			</div>
			<div class="mb-4 flex gap-4 border-b text-sm" role="tablist">
				{#each [["definition", "Definition"], ["benchmarks", "Benchmarks"]] as [id, label] (id)}<button role="tab" aria-selected={tab === id} class="-mb-px pb-2 {tab === id ? 'border-b-2 border-primary font-semibold' : 'text-muted-foreground'}" onclick={() => (tab = id as typeof tab)}>{label}</button>{/each}
			</div>
			{#if error}<p class="mb-3 text-sm text-destructive" role="alert">{error}</p>{/if}
			{#if tab === "definition"}
				<div class="grid gap-6 md:grid-cols-[1fr_300px]">
					<div class="space-y-4">
						<Field id="tn" label="Name" bind:value={t.name} disabled={!mine} />
						<Field id="td" label="Description" bind:value={t.description} disabled={!mine} />
						<div>
							<p class="mb-1 font-semibold">Inputs</p>
							<table class="w-full text-sm"><thead class="text-left text-xs text-muted-foreground"><tr><th>Name</th><th>Sentinel-2</th><th>Landsat</th><th></th></tr></thead>
								<tbody>
									{#each t.inputs as inp, i (i)}
										<tr class="border-t">
											<td><input class="h-7 w-24 rounded border bg-card px-1.5" bind:value={inp.alias} oninput={revalidate} aria-label="Input name" disabled={!mine} /></td>
											<td><select class="h-7 rounded border bg-card px-1" bind:value={inp.s2} disabled={!mine} aria-label="Sentinel-2 band">{#each S2 as b (b)}<option>{b}</option>{/each}</select></td>
											<td><select class="h-7 rounded border bg-card px-1" bind:value={inp.landsat} disabled={!mine} aria-label="Landsat band">{#each L as b (b)}<option>{b}</option>{/each}</select></td>
											<td>{#if mine}<button class="text-xs text-destructive" onclick={() => ((t!.inputs = t!.inputs.filter((_, j) => j !== i)), revalidate())}>Remove</button>{/if}</td>
										</tr>
									{/each}
								</tbody>
							</table>
							{#if mine}<button class="mt-1 text-sm text-primary hover:underline" onclick={() => (t!.inputs = [...t!.inputs, { alias: "swir", s2: "B11", landsat: "swir16", kind: "reflectance" }])}>+ Add input</button>{/if}
						</div>
						<div>
							<p class="mb-1 font-semibold">Constants</p>
							{#each Object.entries(t.constants) as [n, v] (n)}<span class="mr-2 rounded-full border px-2 py-0.5 text-sm">{n} = {v}{#if mine}<button class="ml-1 text-xs text-muted-foreground" aria-label="Remove {n}" onclick={() => { const c = { ...t!.constants }; delete c[n]; t!.constants = c; revalidate(); }}>✕</button>{/if}</span>{/each}
							{#if mine}<div class="mt-1 flex items-center gap-1 text-sm"><input class="h-7 w-16 rounded border bg-card px-1.5" placeholder="L" bind:value={constName} aria-label="Constant name" /> = <input type="number" step="any" class="h-7 w-20 rounded border bg-card px-1.5" bind:value={constValue} aria-label="Constant value" /><Button size="sm" onclick={() => constName && ((t!.constants = { ...t!.constants, [constName]: constValue }), (constName = ""), revalidate())}>Add</Button></div>{/if}
						</div>
						<div>
							<p class="mb-1 font-semibold">Expression</p>
							<textarea class="w-full rounded-md border bg-card p-2 font-mono text-sm {validation && !validation.ok ? 'border-destructive' : ''}" rows="2" bind:value={t.expression} oninput={revalidate} aria-label="Expression" readonly={!mine}></textarea>
							{#if validation?.ok}
								<p class="text-xs text-muted-foreground">Valid · uses {validation.uses?.join(", ")}{validation.range ? ` · output range about ${validation.range[0].toFixed(2)} to ${validation.range[1].toFixed(2)}` : ""}</p>
							{:else if validation?.error}
								<p class="text-xs text-destructive">{validation.error.message}{#if validation.error.suggestion} <button class="text-primary hover:underline" onclick={fix}>Replace with {validation.error.suggestion}</button>{/if}</p>
							{/if}
							<p class="text-xs text-muted-foreground">+ − * / ^, where(condition, a, b), clip, abs, sqrt, log, exp, min, max, mean, isnan. Division by zero gives no data.</p>
						</div>
						<div class="flex items-center gap-3 text-sm">
							<p class="font-semibold">Output</p>
							<select class="h-8 rounded-md border bg-card px-2" bind:value={t.output.type} disabled={!mine} aria-label="Output type"><option value="index">Index (no unit)</option><option value="reflectance">Reflectance</option><option value="other">Other</option></select>
							<span class="text-xs text-muted-foreground">Valid range</span>
							<input type="number" step="any" class="h-8 w-20 rounded-md border bg-card px-2" bind:value={t.output.range[0]} disabled={!mine} aria-label="Range from" /> to <input type="number" step="any" class="h-8 w-20 rounded-md border bg-card px-2" bind:value={t.output.range[1]} disabled={!mine} aria-label="Range to" />
						</div>
						<p class="text-xs text-muted-foreground">Values outside the range are flagged, not clipped.</p>
					</div>
					<aside class="space-y-2 rounded-lg border p-3 text-sm">
						<p class="font-semibold">Preview on a Region</p>
						<select class="h-8 w-full rounded-md border bg-card px-2" bind:value={previewRegion} aria-label="Region">{#each data.regions ?? [] as r (r.id)}<option value={r.id}>{r.name}</option>{/each}</select>
						<input type="date" class="h-8 w-full rounded-md border bg-card px-2" bind:value={previewDate} aria-label="Date" />
						<Button size="sm" onclick={runPreview} disabled={previewing || !previewRegion || !validation?.ok}>{previewing ? "Computing …" : "Preview"}</Button>
						{#if preview}
							<p>Scene {preview.scene_date} · mean {preview.mean?.toFixed(3) ?? "–"} (10th to 90th percentile {preview.p10?.toFixed(2)} to {preview.p90?.toFixed(2)}) · {preview.valid_pixels} valid pixels{preview.out_of_range ? ` · ${preview.out_of_range} outside the valid range` : ""}</p>
						{/if}
						<p class="text-xs text-muted-foreground">Preview only. Not a Result, not graded, not shareable.</p>
						{#if !canShare}<p class="rounded bg-muted p-2 text-xs">To share this Tool with the Project, add a Benchmark and pass it. You can use it yourself now.</p>{/if}
					</aside>
				</div>
			{:else}
				<p class="mb-3 text-sm text-muted-foreground">A Benchmark is a reference case your Tool must reproduce before others can use it.</p>
				{#each t.benchmarks as c, i (i)}
					{@const res = t.benchmark_result.cases?.[i]}
					<div class="mb-3 rounded-lg border p-3 text-sm">
						<div class="mb-2 flex items-center"><p class="flex-1 font-semibold">Case {i + 1}{res ? ` · ${res.status}` : ""}</p>{#if mine}<button class="text-xs text-destructive" onclick={() => (t!.benchmarks = t!.benchmarks.filter((_, j) => j !== i))}>Remove</button>{/if}</div>
						<div class="grid gap-2 sm:grid-cols-2">
							<label class="text-xs">Type<select class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.type} disabled={!mine}><option value="scalar">Region mean</option><option value="statistic">Percentile</option><option value="builtin">Equals a built-in</option></select></label>
							<label class="text-xs">Region<select class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.region_id} disabled={!mine}>{#each data.regions ?? [] as r (r.id)}<option value={r.id}>{r.name}</option>{/each}</select></label>
							<label class="text-xs">Date<input type="date" class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.date} disabled={!mine} /></label>
							{#if c.type === "builtin"}
								<label class="text-xs">Built-in index<select class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.builtin} disabled={!mine}>{#each ["NDVI", "NDWI", "MNDWI", "NDBI", "NBR", "EVI"] as b (b)}<option>{b}</option>{/each}</select></label>
							{:else}
								<label class="text-xs">Expected {c.type === "statistic" ? "percentile value" : "Region mean"}<input type="number" step="any" class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.expected} disabled={!mine} /></label>
							{/if}
							{#if c.type === "statistic"}<label class="text-xs">Percentile<input type="number" min="1" max="99" class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.percentile} disabled={!mine} /></label>{/if}
							<label class="text-xs">Tolerance (±, absolute)<input type="number" step="any" class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" bind:value={c.tolerance} disabled={!mine} /></label>
							<label class="text-xs sm:col-span-2">Source of the expected value<input class="mt-0.5 h-8 w-full rounded-md border bg-card px-2 text-sm" placeholder="Rao et al. 2023, Table 2, site A" bind:value={c.source} disabled={!mine} /></label>
						</div>
						{#if res && res.status !== "queued" && res.status !== "running"}
							<p class="mt-2 text-xs">{res.status === "error" ? res.message : c.type === "builtin" ? `Largest difference from ${c.builtin}: ${res.got?.toFixed(5)}` : `Expected ${res.expected} ± ${c.tolerance} · got ${res.got?.toFixed(3)}${res.status === "failed" ? ` (outside by ${(res.gap! - (c.tolerance ?? 0)).toFixed(3)})` : ""}`} · scene {res.scene_date ?? ""}</p>
							{#if res.status === "failed"}<p class="text-xs text-muted-foreground">Common causes: a band mapped to the wrong sensor band, a constant with the wrong value, or reflectance not scaled.</p>{/if}
						{/if}
					</div>
				{/each}
				{#if mine}<button class="text-sm text-primary hover:underline" onclick={() => (t!.benchmarks = [...t!.benchmarks, { type: "scalar", region_id: data.regions?.[0]?.id ?? "", date: "2024-10-28", expected: null, tolerance: 0.02, source: "" }])}>+ Add another case</button>{/if}
				<div class="mt-4 flex items-center gap-3">
					{#if mine}<Button variant="primary" onclick={runBenchmark} disabled={t.benchmark_result.status === "running" || !t.benchmarks.length}>{t.benchmark_result.status === "running" ? "Running …" : "Run Benchmark"}</Button>{/if}
					<span class="text-xs text-muted-foreground">Uses about 1 compute unit per case</span>
				</div>
				{#if t.benchmark_result.status === "passed"}<p class="mt-3 font-semibold">All cases passed · engine {t.benchmark_result.engine} · {t.benchmark_result.ran_at?.slice(0, 16).replace("T", " ")}</p><p class="text-xs text-muted-foreground">You can now share this Tool with the Project.</p>{/if}
				{#if t.benchmark_result.status === "stale"}<p class="mt-3 text-sm text-check-warn">The definition changed since the last Benchmark. Run it again.</p>{/if}
			{/if}
		</div>
	{/if}
</div>

<Dialog open={shareOpen} title="Share {t?.name} with the Project?" onclose={() => (shareOpen = false)}>
	<p class="text-sm">All Editors in {current.project?.name} can use it in their Pipelines. Its Benchmark ({t?.benchmarks.length} case{t?.benchmarks.length === 1 ? "" : "s"}, passed on engine {t?.benchmark_result.engine}) is shown wherever it is used.</p>
	<label class="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" bind:checked={library} />Also add to my personal library</label>
	{#snippet actions()}<Button onclick={() => (shareOpen = false)}>Cancel</Button><Button variant="primary" onclick={share}>Share with Project</Button>{/snippet}
</Dialog>
