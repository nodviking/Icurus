<script lang="ts">
	import { untrack } from "svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import CheckRow from "../../components/CheckRow.svelte";
	import Grade from "../../components/Grade.svelte";
	import PartitionBar from "../../components/PartitionBar.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Tbd from "../../components/Tbd.svelte";
	import ExportMenu from "./ExportMenu.svelte";
	import CommentThreads from "../comments/CommentThreads.svelte";
	import { comments } from "../comments/comments.svelte";
	import { api, ApiError } from "../../api/client";
	import type { ResultFull } from "../../api/types";
	import { data } from "../data.svelte";
	import { jobs } from "../jobs.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { area, date, share } from "../../format";

	/**
	 * The Inspector in Result mode, in its fixed order (ICU-IA-001 §8.6): header; After checks;
	 * Before checks and No valid data; partition bar; reasons; tabs; actions.
	 */
	let { id }: { id: string } = $props();
	const k = getKernel();
	let r = $state<ResultFull | null>(null);
	let error = $state<string | null>(null);
	let tab = $state<"summary" | "checks" | "history" | "comments">("summary");
	let openCheck = $state<string | null>(null);
	let exportOpen = $state(false);
	// load once per Result id; the cache is read untracked so writing it does not re-run this
	$effect(() => {
		const rid = id;
		r = untrack(() => data.full[rid]) ?? null;
		error = null;
		data.result(rid).then(
			(x) => rid === id && (r = x),
			(e) => (error = e instanceof ApiError ? e.message : String(e))
		);
	});
	$effect(() => {
		if (data.full[id]) r = data.full[id];
	});
	const running = $derived(r && ["queued", "running", "checking"].includes(r.status));
	const job = $derived(jobs.list.find((j) => j.result_id === id));
	const capped = $derived(r?.checks?.find((c) => c.status === "could_not_run"));
	const periods = $derived.by(() => {
		const d = (r?.evidence?.data ?? []).filter((x) => !x.role);
		const byDate = [...new Set(d.map((x) => x.date))].sort();
		return byDate;
	});
	const sources = $derived([...new Set((r?.evidence?.data ?? []).map((d) => d.collection_title))].join(" · "));
	const label = $derived(r?.values?.measure ?? "change");
	const commentCount = $derived(comments.threads(`result:${id}`).filter((t) => !t.root.resolved).length);
	// a notification opens the Comments tab with the thread highlighted (WS-12.a)
	$effect(() => {
		if (nav.ws.comment && comments.all?.some((c) => c.id === nav.ws.comment && c.anchor === `result:${id}`)) tab = "comments";
	});
	const reasons = $derived((r?.checks ?? []).filter((c) => c.status === "warn" || c.status === "fail"));
	const evidence = (etab: "data" | "method" | "checks" | "accounting" | "models" | "reproduce" = "data") => nav.set({ drawer: "evidence", etab });

	// WS-02.j: the field a hovered citation names is highlighted here at the same moment
	$effect(() => {
		const h = data.highlight;
		if (!h) return;
		const m = /^checks\.cc(\d)\./.exec(h) ?? /explained_by_check_km2\.CC-(\d)/.exec(h);
		if (m) {
			tab = "checks";
			openCheck = `CC-${m[1]}`;
		}
	});
	const hl = (path: string) => (data.highlight === path ? "rounded bg-brand-soft ring-2 ring-primary/40" : "");
	function showMask(cid: string) {
		openCheck = openCheck === cid ? null : cid;
		void nav.set({ mask: openCheck ? cid.toLowerCase() : null });
	}
	async function rerun() {
		if (!r) return;
		try {
			const out = await api.post<{ result_id: string }>(`/projects/${current.id}/plans/${r.pipeline_id}/run`, { confirm_cost: true });
			await data.loadResults();
			await nav.set({ sel: { kind: "result", id: out.result_id } });
		} catch (e) {
			k.sys.notify.toast(e instanceof ApiError ? e.message : String(e), "error");
		}
	}
	async function cancel() {
		if (job) await api.post(`/projects/${current.id}/jobs/${job.id}/cancel`);
	}
	function changeText(v: ResultFull["versions"][number], prev: ResultFull["versions"][number] | undefined) {
		if (!prev) return "From the plan";
		return v.pipeline_id === prev.pipeline_id ? "Re-run of the same Pipeline" : `Pipeline ${v.pipeline_id}`;
	}
</script>

{#if error}
	<p class="text-sm text-destructive">{error}</p>
{:else if !r}
	<Skeleton rows={6} />
{:else}
	<div class="space-y-3 text-sm">
		<div class="flex items-start gap-2">
			<div class="min-w-0 flex-1">
				<p class="font-semibold">{r.title}, v{r.version}</p>
				<p class="text-xs text-muted-foreground">{r.region?.name ?? ""}{r.author ? ` · ${r.author.name}` : ""}</p>
			</div>
			{#if r.status === "complete"}<Grade grade={r.grade} reasons={r.reasons} onevidence={() => evidence("checks")} />{/if}
		</div>

		{#if running}
			<div class="rounded-md border p-3">
				<p class="mb-1 font-medium">{r.status === "checking" ? "Checking" : r.status === "queued" ? "Waiting" : "Running"}</p>
				<div class="mb-2 h-1.5 overflow-hidden rounded bg-muted"><div class="h-full bg-primary transition-all" style:width="{Math.round((job?.progress ?? 0) * 100)}%"></div></div>
				<ul class="max-h-40 space-y-0.5 overflow-y-auto text-xs">
					{#each (job?.log ?? []).filter((e) => e.type === "step_finished" || e.type === "check_finished") as e, i (i)}
						<li class="flex gap-1.5">{#if e.type === "check_finished"}<span>{(e.check as { id: string }).id} {(e.check as { status: string }).status.replace("_", " ")}</span>{:else}<Icon name="check" size={12} class="text-check-pass" /><span class="truncate">{e.title}</span>{#if e.cached}<span class="text-muted-foreground">cached</span>{/if}{/if}</li>
					{/each}
				</ul>
				<div class="mt-2 flex gap-2"><Button size="sm" onclick={() => nav.set({ drawer: "log" })}>Open Job log</Button><Button size="sm" onclick={cancel}>Cancel run</Button></div>
			</div>
		{:else if r.status === "failed"}
			<div class="rounded-md border border-destructive/40 p-3">
				<p class="text-xs text-muted-foreground">Failed{r.error?.step ? ` at step ${r.error.step.replace("s", "")}` : ""}</p>
				<p class="mb-1">{r.error?.message}</p>
				{#if r.error?.recovery}<p class="mb-2 text-xs text-muted-foreground">{r.error.recovery}</p>{/if}
				<div class="flex gap-3 text-sm"><button class="text-primary hover:underline" onclick={() => nav.set({ drawer: "log" })}>Open Job log</button><button class="text-primary hover:underline" onclick={() => nav.set({ drawer: "pipeline" })}>Edit and re-run</button></div>
			</div>
		{:else if r.status === "cancelled"}
			<p class="text-muted-foreground">This run was cancelled and has no values.</p>
		{:else}
			<div>
				<p class="flex items-center gap-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">After checks {#if r.demo}<span class="rounded-full border px-1.5 text-[10px] normal-case">Demo data</span>{/if}</p>
				<p class="text-2xl font-semibold {hl('values.after_checks_km2')}">{area(r.values.after_checks_km2)}</p>
				<p class="text-xs text-muted-foreground">{label}</p>
			</div>
			<p class="text-xs text-muted-foreground"><span class={hl("values.before_checks_km2")}>Before checks {area(r.values.before_checks_km2)}</span> · <span class={hl("values.no_valid_data_km2")}>No valid data {area(r.values.no_valid_data_km2)}</span></p>
			<PartitionBar values={r.values} onsegment={(p) => nav.set({ mask: p === "after" ? null : p === "cc-5" ? "cc-5" : p })} highlight={nav.ws.mask} />
			{#if capped}
				<div class="rounded-md border border-check-warn/50 bg-warning-muted p-2.5 text-xs">
					<p class="mb-1 font-medium">Capped at C: the {capped.name.toLowerCase()} check could not run, so {capped.id === "CC-2" ? "terrain effects are not removed" : "its confounder is not removed"}.</p>
					<p class="mb-2 text-muted-foreground">{capped.reason}</p>
					{#if current.canEdit}<Button size="sm" onclick={rerun}>Retry check</Button>{/if}
				</div>
			{/if}
			{#if reasons.length}
				<ul class="space-y-1 text-xs">
					{#each reasons as c (c.id)}<li class="flex gap-1.5"><Icon name={c.status === "fail" ? "circle-x" : "triangle-alert"} size={12} class="mt-0.5 shrink-0 {c.status === 'fail' ? 'text-check-fail' : 'text-check-warn'}" /><span>{c.reason}</span></li>{/each}
				</ul>
			{/if}
		{/if}

		<div class="flex gap-3 border-b text-xs" role="tablist">
			{#each [["summary", "Summary"], ["checks", "Checks"], ["history", "History"], ["comments", `Comments${commentCount ? ` (${commentCount})` : ""}`]] as [t, l] (t)}
				<button role="tab" aria-selected={tab === t} class="-mb-px py-1.5 {tab === t ? 'border-b-2 border-primary font-semibold' : 'text-muted-foreground'}" onclick={() => (tab = t as typeof tab)}>{l}</button>
			{/each}
		</div>

		{#if tab === "summary"}
			{#if periods.length}<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Periods</p><p>{periods.map((d, i) => `${String.fromCharCode(65 + i)}: ${date(d)}`).join(" · ")}</p></div>{/if}
			{#if sources}<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Sources</p><p>{sources}</p></div>{/if}
			{#if r.status === "complete"}
				<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Coverage</p><p>{share(r.values.coverage)} of the Region has valid data</p></div>
				<Tbd label="By land cover" note="Needs ESA WorldCover classes in the run; the Data table lists the partition now." />
			{/if}
		{:else if tab === "checks"}
			<div class="space-y-0.5">
				{#each r.checks ?? [] as c (c.id)}
					<CheckRow check={c} active={openCheck === c.id} onclick={() => showMask(c.id)} />
					{#if openCheck === c.id}
						<div class="mb-1 ml-6 rounded bg-muted/60 p-2 text-xs">
							<p>{c.reason}</p>
							{#if c.explained_km2}<p class="mt-1">Explains {area(c.explained_km2)} of the {label}.</p>{/if}
							<a class="mt-1 inline-block text-primary hover:underline" href="/methods/checks/{c.id.toLowerCase()}">How this check works</a>
						</div>
					{/if}
				{/each}
			</div>
		{:else if tab === "history"}
			<div class="space-y-2">
				{#each r.versions as v, i (v.id)}
					<div class="rounded-md border p-2 {v.id === r.id ? 'border-primary' : ''}">
						<p class="font-medium">Version {v.version}{v.id === r.id ? " (shown)" : ""}</p>
						<p class="text-xs text-muted-foreground">{date(v.created_at)} · {changeText(v, r.versions[i + 1])}</p>
						{#if v.after_checks_km2 != null}<p class="text-xs">After checks {area(v.after_checks_km2)}{#if r.versions[i + 1]?.after_checks_km2 != null} (was {area(r.versions[i + 1].after_checks_km2!)}){/if} · grade {v.grade ?? "–"}</p>{/if}
						{#if v.id !== r.id}
							<div class="mt-1 flex gap-3 text-xs"><button class="text-primary hover:underline" onclick={() => nav.set({ sel: { kind: "result", id: v.id } })}>Open</button><button class="text-primary hover:underline" onclick={() => nav.set({ cmp: v.id, view: "compare" })}>Compare with v{r.version}</button></div>
						{/if}
					</div>
				{/each}
				<Tbd label="Retention of old versions (OQ-7)" />
			</div>
		{:else}
			<CommentThreads anchor="result:{r.id}" note="On version {r.version} · visible to all members" />
		{/if}

		<div class="flex flex-wrap gap-1.5 border-t pt-3">
			<Button size="sm" variant="primary" onclick={() => evidence()} disabled={r.status !== "complete"} reason="Evidence exists once the run is complete.">Open Evidence</Button>
			<Button size="sm" onclick={() => nav.set({ drawer: "pipeline" })}>Show Pipeline</Button>
			<Button size="sm" onclick={() => nav.set({ view: "compare" })} disabled={r.status !== "complete"} reason="Compare needs a complete Result.">Compare</Button>
			<Button size="sm" onclick={() => nav.set({ split: "paper" })} disabled={!current.canEdit || r.status !== "complete"} reason={current.canEdit ? "Only complete Results can go into the Paper." : "Viewers can read and comment."}>Add to Paper</Button>
			<Button size="sm" onclick={() => nav.set({ share: "snapshots" })} disabled={current.role !== "owner" || r.status !== "complete"} reason="Only Owners can create Snapshots for now.">Snapshot</Button>
			<div class="relative">
				<Button size="sm" onclick={() => (exportOpen = !exportOpen)} disabled={r.status !== "complete"} reason="Export needs a complete Result.">Export</Button>
				{#if exportOpen}<ExportMenu result={r} onclose={() => (exportOpen = false)} />{/if}
			</div>
		</div>
	</div>
{/if}
