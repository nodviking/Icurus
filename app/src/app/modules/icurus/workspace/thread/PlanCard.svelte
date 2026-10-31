<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import CheckRow from "../../components/CheckRow.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import AssumptionPopover from "./AssumptionPopover.svelte";
	import { api, ApiError } from "../../api/client";
	import type { Check, MessageT, PlanView } from "../../api/types";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { jobs } from "../jobs.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ui } from "../../ui.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { area } from "../../format";

	/**
	 * WS-02.e Plan review card; WS-02.f changing an assumption; WS-02.g/h the same card as a progress
	 * card while the run proceeds. Nothing runs without Run (or Ctrl + Enter).
	 */
	let { message, latest }: { message: MessageT; latest: boolean } = $props();
	const k = getKernel();
	let plan = $state<PlanView | null>(null);
	let error = $state<string | null>(null);
	let editing = $state<{ field: string; text: string; anchor: DOMRect } | null>(null);
	let confirm = $state(false);
	let busy = $state(false);
	const planId = $derived(message.data.plan_id!);
	$effect(() => {
		const id = planId;
		api.get<PlanView>(`/projects/${current.id}/plans/${id}`).then(
			async (p) => {
				if (id !== planId) return;
				plan = p;
				// the stage shows the Region the plan will use (WS-02.e annotation 6)
				if (latest && !message.data.result_id && !nav.ws.sel) {
					await data.loadRegions();
					const g = data.region(String((p.plan.region as { ref?: string } | undefined)?.ref ?? "").split(":")[1])?.geometry;
					if (g) stage.flyTo = g;
				}
			},
			(e) => (error = e instanceof ApiError ? e.message : String(e))
		);
	});
	const resultId = $derived(message.data.result_id ?? null);
	const job = $derived(resultId ? jobs.list.find((j) => j.result_id === resultId) : null);
	const result = $derived(resultId ? data.results?.find((r) => r.id === resultId) : null);
	const stepsDone = $derived((job?.log ?? []).filter((e) => e.type === "step_finished"));
	const checksDone = $derived((job?.log ?? []).filter((e) => e.type === "check_finished").map((e) => e.check as Check));
	const running = $derived(!!resultId && (!result || ["queued", "running", "checking"].includes(result.status)));
	const region = $derived(plan ? data.region(String((plan.plan.region as { ref?: string } | undefined)?.ref ?? "").split(":")[1]) : null);
	const viewer = $derived(current.role === "viewer");
	const quotaLeft = $derived(plan ? Math.max(0, plan.quota.limit_units - plan.quota.used_units) : 0);
	const sources = $derived((plan?.plan.sources as string[] | undefined) ?? []);
	const sourceNames: Record<string, string> = { "sentinel-2-l2a": "Sentinel-2 Level-2A", "landsat-c2-l2": "Landsat 8 and 9 C2 L2", "sentinel-1-rtc": "Sentinel-1 RTC", "cop-dem-glo-30": "Copernicus DEM GLO-30" };

	async function run(confirmCost = false) {
		if (!plan || busy) return;
		busy = true;
		try {
			await api.post<{ result_id: string }>(`/projects/${current.id}/plans/${plan.id}/run`, { confirm_cost: confirmCost });
			await data.loadResults();
			await data.loadJobs();
			confirm = false;
		} catch (e) {
			if (e instanceof ApiError && e.code === "confirm_cost") confirm = true;
			else k.sys.notify.toast(e instanceof ApiError ? e.message : String(e), "error");
		} finally {
			busy = false;
		}
	}
	async function cancel() {
		if (job) await api.post(`/projects/${current.id}/jobs/${job.id}/cancel`);
	}
	// Ctrl + Enter runs the plan in review (IA §9.4)
	$effect(() => {
		const inReview = latest && !resultId && !!plan && !viewer;
		k.context.set("icurus.planInReview", inReview);
		if (!inReview) return;
		const h = () => void run();
		ui.runPlan = h;
		return () => {
			if (ui.runPlan === h) ui.runPlan = null;
		};
	});
	function windowText(w: string) {
		const [a, b] = w.split("/").map((d) => new Date(d));
		const f = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
		return `${f(a)} to ${f(b)} ${b.getFullYear()}`;
	}
	async function applied(p: PlanView) {
		plan = p;
		editing = null;
		await data.loadRegions();
		const g = data.region(String((p.plan.region as { ref?: string } | undefined)?.ref ?? "").split(":")[1])?.geometry;
		if (g) stage.flyTo = g;
	}
</script>

<div class="rounded-lg border bg-card p-3 text-sm">
	{#if error}
		<p class="text-destructive">{error}</p>
	{:else if !plan}
		<Skeleton rows={5} height={16} gap={8} />
	{:else if resultId}
		{#if running}
			<div class="mb-2 flex items-center gap-2">
				<span class="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>
				<p class="flex-1 font-semibold">Running · step {Math.min(stepsDone.length + 1, plan.steps.length)} of {plan.steps.length}</p>
				<button class="text-xs text-primary hover:underline" onclick={cancel}>Cancel</button>
			</div>
			<div class="mb-2 h-1 overflow-hidden rounded bg-muted"><div class="h-full bg-primary transition-all" style:width="{Math.round((job?.progress ?? 0) * 100)}%"></div></div>
			<ol class="space-y-0.5 text-xs">
				{#each plan.summary as line, i (line)}
					{@const groupDone = plan.steps.filter((s) => s.group === i + 1).every((s) => stepsDone.some((d) => d.step === s.id))}
					<li class="flex items-start gap-1.5"><Icon name={groupDone ? "check" : "circle"} size={12} class="mt-0.5 shrink-0 {groupDone ? 'text-check-pass' : 'text-muted-foreground'}" /><span class={groupDone ? "" : "text-muted-foreground"}>{line}</span></li>
				{/each}
			</ol>
			{#if checksDone.length}
				<p class="mt-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Checks ({checksDone.length} of 8) · no grade yet</p>
				{#each checksDone as c (c.id)}<CheckRow check={{ ...c, detail: c.detail ?? {} }} compact />{/each}
			{/if}
			<div class="mt-2 flex gap-3 text-xs"><button class="text-primary hover:underline" onclick={() => (jobs.popover = true)}>Open Job log</button></div>
		{:else}
			<p class="flex items-center gap-2 text-xs text-muted-foreground"><Icon name="check" size={12} class="text-check-pass" />Ran {plan.plan.title}{result ? `, v${result.version} · ${result.status === "complete" ? "complete" : result.status}` : ""}</p>
		{/if}
	{:else}
		<div class="mb-2 flex items-baseline gap-2">
			<p class="font-semibold">Plan · {plan.summary.length} steps</p>
			<span class="flex-1"></span>
			<span class="text-xs text-muted-foreground">about {plan.estimate.seconds < 90 ? `${plan.estimate.seconds} s` : `${Math.round(plan.estimate.seconds / 60)} min`} · {plan.estimate.compute_units} units</span>
		</div>
		<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Region</p>
		<button class="mb-1 rounded-full border px-2 py-0.5 text-xs hover:border-primary" onclick={() => region && nav.set({ sel: { kind: "region", id: region.id } })}>{plan.plan.region_name}{region ? ` · ${area(region.area_km2)}` : ""}</button>
		<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Periods</p>
		<div class="mb-2 flex flex-wrap gap-1">
			{#each plan.plan.periods as p, i (p.label)}<span class="rounded-full border px-2 py-0.5 text-xs">{String.fromCharCode(65 + i)}: {windowText(p.window)}</span>{/each}
		</div>
		{#if plan.assumptions.length}
			<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Assumptions</p>
			<div class="mb-2 space-y-0.5 rounded bg-brand-soft p-1.5">
				{#each plan.assumptions as a (a.field)}
					<div class="flex items-start gap-2 text-xs">
						<span class="flex-1">{a.text}</span>
						{#if !viewer && ["buffer_km", "max_cloud", "measure.threshold", "season"].includes(a.field)}
							<button class="shrink-0 text-primary hover:underline" onclick={(e) => (editing = { field: a.field, text: a.text, anchor: (e.currentTarget as HTMLElement).getBoundingClientRect() })}>Change</button>
						{/if}
					</div>
				{/each}
			</div>
		{/if}
		<p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Steps</p>
		<ol class="mb-2 list-decimal space-y-0.5 pl-5 text-xs">{#each plan.summary as line (line)}<li>{line}</li>{/each}</ol>
		<details class="mb-2 text-xs">
			<summary class="cursor-pointer text-muted-foreground">Data and checks</summary>
			<p class="mt-1">{sources.map((s) => sourceNames[s] ?? s).join(" · ")}</p>
			<p>CC-1 to CC-8 run where they apply; a check that does not apply says so.</p>
		</details>
		{#if plan.problems.length}
			<div class="mb-2 rounded border border-destructive/40 p-2 text-xs">{#each plan.problems as pr, i (i)}<p>{pr.step}: {pr.message}</p>{/each}</div>
		{/if}
		{#if confirm}
			<div class="mb-2 rounded border border-check-warn/50 bg-warning-muted p-2 text-xs">
				<p class="mb-1 font-medium">This run is larger than usual: {plan.estimate.compute_units} units of {quotaLeft.toFixed(0)} left this month.</p>
				<Button size="sm" variant="primary" onclick={() => run(true)}>Run anyway</Button>
			</div>
		{/if}
		<div class="flex items-center gap-2">
			{#if viewer}
				<Button size="sm" variant="primary" disabled reason="Viewers can read and comment.">Run</Button>
			{:else}
				<Button size="sm" variant="primary" onclick={() => run()} disabled={busy || !!plan.problems.length || plan.blocked} reason={plan.blocked ? "This run is above the hard limit per run." : "The plan does not pass validation."}>Run</Button>
				<span class="text-[10px] text-muted-foreground">Ctrl Enter</span>
			{/if}
			<button class="text-xs text-primary hover:underline" onclick={() => nav.set({ drawer: "pipeline", sel: null }).then(() => (ui.draftPlan = plan))}>Edit steps</button>
			<span class="flex-1"></span>
			<span class="text-[10px] text-muted-foreground">{plan.estimate.compute_units} of {quotaLeft.toFixed(0)} units left</span>
		</div>
	{/if}
</div>

{#if editing && plan}
	<AssumptionPopover {plan} field={editing.field} text={editing.text} anchor={editing.anchor} onclose={() => (editing = null)} onapplied={applied} />
{/if}
