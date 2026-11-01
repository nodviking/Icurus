<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import { api, ApiError } from "../../api/client";
	import type { PlanView } from "../../api/types";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ui } from "../../ui.svelte";
	import { toolRegistry, type ParamSchema, type ToolDesc } from "./tools.svelte";

	/**
	 * WS-05.b Step selected, parameter edited: parameters with type, unit and range from the Tool
	 * contract; invalid values are refused in place; the consequence of running is stated (P5).
	 */
	let { plan, stepId }: { plan: PlanView; stepId: string } = $props();
	const k = getKernel();
	let tools = $state<ToolDesc[]>([]);
	let edits = $state<Record<string, unknown>>({});
	let error = $state<string | null>(null);
	let busy = $state(false);
	let replaced = $state<string | null>(null);
	$effect(() => void toolRegistry().then((t) => (tools = t)));
	const step = $derived(plan.spec.steps.find((s) => s.id === stepId));
	const desc = $derived(tools.find((t) => t.id === (replaced ?? step?.tool)));
	const assumed = $derived(new Set(plan.assumptions.map((a) => a.field)));
	const params = $derived(Object.entries(desc?.params.properties ?? {}) as [string, ParamSchema][]);
	const problems = $derived(plan.problems.filter((p) => p.step === stepId));
	$effect(() => {
		void stepId;
		edits = {};
		replaced = null;
		error = null;
	});
	const WORDS: Record<string, string> = { min_slope_deg: "Steeper than (degrees)", min_patch_m2: "Smallest patch (m²)", max_cloud: "Cloud limit (%)", resolution: "Pixel size (m)", measure_label: "Name of the measure", exclude_permanent_water: "Exclude permanent water", optical: "Optical data", window_px: "Filter window (pixels)", dilation_px: "Widen cloud by (pixels)" };
	function label(name: string, p: ParamSchema) {
		if (WORDS[name]) return WORDS[name];
		const t = p.title ?? name;
		return t.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
	}
	function kind(p: ParamSchema) {
		const t = p.type ?? p.anyOf?.find((x) => x.type && x.type !== "null")?.type;
		const options = p.enum ?? p.anyOf?.flatMap((x) => x.enum ?? (x.const ? [x.const] : [])) ?? [];
		return { t, options: options.length ? options : null };
	}
	function value(name: string) {
		return name in edits ? edits[name] : (step?.params[name] ?? desc?.params.properties?.[name]?.default ?? "");
	}
	function set(name: string, raw: string, t: string | undefined) {
		const p = (desc!.params.properties ?? {})[name] as ParamSchema;
		if (t === "number" || t === "integer") {
			const v = Number(raw);
			const lo = p.minimum ?? p.exclusiveMinimum;
			if (raw === "" || Number.isNaN(v) || (lo != null && v < lo) || (p.maximum != null && v > p.maximum)) return void (error = `${p.title ?? name} must be between ${lo ?? "−∞"} and ${p.maximum ?? "∞"}.`);
			edits = { ...edits, [name]: t === "integer" ? Math.round(v) : v };
		} else if (t === "boolean") edits = { ...edits, [name]: raw === "true" };
		else edits = { ...edits, [name]: raw };
		error = null;
	}
	const changed = $derived(Object.keys(edits).length > 0 || replaced);
	const willVersion = $derived(plan.status !== "draft");
	async function apply(run: boolean) {
		if (!step) return;
		busy = true;
		error = null;
		try {
			const steps = plan.spec.steps.map((s) => (s.id === stepId ? { ...s, tool: replaced ?? s.tool, params: { ...s.params, ...edits } } : s));
			const next = await api.patch<PlanView>(`/projects/${current.id}/plans/${plan.id}`, { steps });
			if (next.problems.length) {
				ui.editPlan = next;
				error = next.problems[0].message;
				return;
			}
			ui.editPlan = next;
			edits = {};
			if (run) {
				const out = await api.post<{ result_id: string }>(`/projects/${current.id}/plans/${next.id}/run`, { confirm_cost: true });
				await data.loadResults();
				k.sys.notify.toast(`Running as version ${next.version}. Version ${plan.version} stays as it is.`);
				await nav.set({ sel: { kind: "result", id: out.result_id }, drawer: "pipeline" });
			}
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
	const compatible = $derived(problems.flatMap((p) => (p as { compatible?: string[] }).compatible ?? []));
</script>

{#if step && desc}
	<div class="space-y-3 text-sm">
		<div>
			<p class="font-semibold">{plan.steps.find((s) => s.id === stepId)?.title}</p>
			<p class="text-xs text-muted-foreground">{desc.id} {desc.name} · version {desc.version}{desc.deterministic ? "" : " · non-deterministic"}</p>
		</div>
		{#each params as [name, p] (name)}
			{@const kd = kind(p)}
			<div>
				<label class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase" for="sp-{name}">{label(name, p)}</label>
				{#if kd.options}
					<select id="sp-{name}" class="h-8 w-full rounded-md border bg-card px-2" value={String(value(name))} disabled={!current.canEdit} onchange={(e) => set(name, (e.target as HTMLSelectElement).value, "string")}>{#each kd.options as o (o)}<option value={o}>{o}</option>{/each}</select>
				{:else if kd.t === "boolean"}
					<select id="sp-{name}" class="h-8 w-full rounded-md border bg-card px-2" value={String(value(name))} disabled={!current.canEdit} onchange={(e) => set(name, (e.target as HTMLSelectElement).value, "boolean")}><option value="true">Yes</option><option value="false">No</option></select>
				{:else if kd.t === "number" || kd.t === "integer"}
					<input id="sp-{name}" type="number" step="any" class="h-8 w-full rounded-md border bg-card px-2" value={value(name) as number} disabled={!current.canEdit} onchange={(e) => set(name, (e.target as HTMLInputElement).value, kd.t)} />
				{:else if kd.t === "string"}
					<input id="sp-{name}" class="h-8 w-full rounded-md border bg-card px-2" value={String(value(name) ?? "")} disabled={!current.canEdit} onchange={(e) => set(name, (e.target as HTMLInputElement).value, "string")} />
				{:else}
					<p class="font-mono text-xs">{JSON.stringify(value(name))}</p>
				{/if}
				<p class="text-xs text-muted-foreground">{p.description ?? ""}{name in edits ? ` Was ${JSON.stringify(step.params[name] ?? p.default)}.` : ""}{(name === "max_cloud" && assumed.has("max_cloud")) || (name === "threshold" && assumed.has("measure.threshold")) ? " Assumed by ICURUS." : ""}{p.minimum != null || p.maximum != null ? ` Range ${p.minimum ?? p.exclusiveMinimum ?? "−∞"} to ${p.maximum ?? "∞"}.` : ""}</p>
			</div>
		{:else}
			<p class="text-xs text-muted-foreground">This step has no parameters.</p>
		{/each}
		<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Inputs</p><p class="text-xs">{Object.entries(step.inputs).map(([n, k2]) => `${n} (from ${k2})`).join(" · ") || "The Region"}</p></div>
		<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Outputs</p><p class="text-xs">{Object.keys(desc.outputs).join(" · ")}</p></div>
		{#if problems.length}
			<div class="rounded-md border border-destructive/40 p-2 text-xs">
				{#each problems as pr, i (i)}<p>{pr.message}</p>{/each}
				{#if compatible.length}<p class="mt-1 text-[11px] font-semibold text-muted-foreground uppercase">Compatible Tools</p><p>{compatible.join(" · ")}</p>{/if}
			</div>
		{/if}
		{#if error}<p class="text-xs text-destructive" role="alert">{error}</p>{/if}
		{#if current.canEdit}
			{#if willVersion && changed}<p class="text-xs">Running will create version {plan.version + 1}. Version {plan.version} stays as it is.</p>{/if}
			<div class="flex gap-2">
				<Button size="sm" variant="primary" onclick={() => apply(true)} disabled={!changed || busy || !!error}>Run</Button>
				<Button size="sm" onclick={() => apply(false)} disabled={!changed || busy || !!error}>Apply</Button>
				<Button size="sm" onclick={() => ((edits = {}), (replaced = null), (error = null))} disabled={!changed}>Revert</Button>
			</div>
			<p class="text-xs text-muted-foreground">Steps before this one are reused from cache; this step and those after it run again.</p>
		{/if}
	</div>
{:else}
	<p class="text-sm text-muted-foreground">Loading the step …</p>
{/if}
