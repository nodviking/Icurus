<script lang="ts">
	import "maplibre-gl/dist/maplibre-gl.css";
	import Logo from "../../components/Logo.svelte";
	import Banner from "../../components/Banner.svelte";
	import Button from "../../components/Button.svelte";
	import CheckRow from "../../components/CheckRow.svelte";
	import Grade from "../../components/Grade.svelte";
	import PartitionBar from "../../components/PartitionBar.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import Evidence from "../../workspace/drawer/Evidence.svelte";
	import { api, apiBase, ApiError } from "../../api/client";
	import type { ResultFull } from "../../api/types";
	import { nav } from "../../nav/nav.svelte";
	import { styleFor } from "../../workspace/stage/basemaps";
	import { area, date } from "../../format";

	/**
	 * PB-03 Snapshot: a frozen, read-only Result (R-18). Low-bandwidth first (NF-9): a pre-rendered
	 * image, then interactive tiles on request. The Evidence card is included in full (P2).
	 */
	let { token }: { token: string } = $props();
	interface View {
		kind: string;
		title: string;
		created_at: string;
		shared_by: string | null;
		preview: boolean;
		frozen: ResultFull & { project: { name: string; demo: boolean }; author: { name: string; affiliation?: string } | null; pipeline_summary: string[] };
	}
	let v = $state<View | null>(null);
	let gone = $state<"withdrawn" | "missing" | null>(null);
	let interactive = $state(false);
	let mapEl = $state<HTMLDivElement>();
	const lite = $derived.by(() => {
		if (nav.url.searchParams.has("lite")) return nav.url.searchParams.get("lite") === "1";
		try {
			const saved = localStorage.getItem("icurus.lite");
			if (saved) return saved === "1";
		} catch {
			/* storage may be blocked */
		}
		const c = (navigator as unknown as { connection?: { saveData?: boolean; effectiveType?: string } }).connection;
		return !!(c?.saveData || (c?.effectiveType && /2g/.test(c.effectiveType)));
	});
	const showEvidence = $derived(nav.url.hash === "#evidence");
	$effect(() => {
		api.get<View>(`/public/snapshots/${encodeURIComponent(token)}`).then(
			(x) => (v = x),
			(e) => (gone = e instanceof ApiError && e.status === 410 ? "withdrawn" : "missing")
		);
	});
	const base = $derived(`${apiBase()}/public/snapshots/${encodeURIComponent(token)}`);
	const r = $derived(v?.frozen);
	const demo = $derived(!!r?.project?.demo);
	const reasons = $derived((r?.checks ?? []).filter((c) => c.status === "warn" || c.status === "fail"));
	const periods = $derived([...new Set((r?.evidence?.data ?? []).filter((d) => !d.role).map((d) => d.date))].sort());
	function toggleLite() {
		try {
			localStorage.setItem("icurus.lite", lite ? "0" : "1");
		} catch {
			/* remembered per device only when storage works */
		}
		void nav.go(`/s/${token}?lite=${lite ? 0 : 1}`, { replace: true });
	}
	$effect(() => {
		if (!interactive || !mapEl || !r) return;
		let m: { remove(): void } | null = null;
		void import("maplibre-gl").then(({ default: ml }) => {
			const map = new ml.Map({ container: mapEl!, style: styleFor("imagery"), attributionControl: { compact: true } });
			m = map;
			map.on("load", () => {
				const layers = r.outputs.layers;
				const i = layers.findIndex((l) => l.kind === "result");
				map.addSource("res", { type: "raster", tiles: [`${base}/tiles/${i}/{z}/{x}/{y}.png`], tileSize: 256 });
				map.addLayer({ id: "res", type: "raster", source: "res", paint: { "raster-resampling": "nearest" } });
				const b = r.region?.bbox;
				if (b) map.fitBounds(b as [number, number, number, number], { padding: 30, duration: 0 });
			});
		});
		return () => m?.remove();
	});
</script>

<svelte:head><title>{v ? `${v.title} · ICURUS Snapshot` : "ICURUS Snapshot"}</title></svelte:head>

<div class="h-full overflow-y-auto bg-background">
	<header class="flex h-[56px] items-center gap-3 border-b bg-titlebar pr-4" style:padding-left="max(16px, var(--fw-titlebar-inset, 0px))" data-tauri-drag-region>
		<a href="/" class="flex items-center gap-2"><Logo label /></a>
		{#if v}<span class="rounded-full border px-2 text-[11px]">{v.kind === "paper" ? "Snapshot of a Paper" : "Snapshot"}</span>{#if lite}<span class="rounded-full border px-2 text-[11px]">Lite</span>{/if}<span class="text-xs text-muted-foreground">Read-only · nothing is re-run</span>{/if}
	</header>
	<main class="mx-auto max-w-[1120px] px-4 py-6">
		{#if gone}
			<div class="py-20 text-center">
				<h1 class="mb-3 text-2xl font-semibold">{gone === "withdrawn" ? "This Snapshot was withdrawn" : "We could not find this Snapshot"}</h1>
				<Button href="/">About ICURUS</Button>
			</div>
		{:else if !v || !r}
			<Skeleton rows={6} height={28} />
		{:else if v.kind === "paper"}
			<p class="text-muted-foreground">Paper Snapshots render here with their frozen figures.</p>
		{:else if showEvidence}
			<div class="mb-4 flex items-center gap-3">
				<h1 class="flex-1 text-xl font-semibold">Evidence · {v.title}, v{r.version}</h1>
				<Button href="/s/{token}">Back to the Result</Button>
			</div>
			<div class="rounded-lg border bg-card p-4">
				<div class="mb-3 flex gap-4 text-sm" role="tablist">
					{#each ["data", "method", "checks", "accounting", "models", "reproduce"] as t (t)}
						<button role="tab" aria-selected={(nav.ws.etab ?? "data") === t} class="capitalize {(nav.ws.etab ?? 'data') === t ? 'font-semibold underline underline-offset-4' : 'text-muted-foreground'}" onclick={() => nav.go(`/s/${token}?etab=${t}#evidence`, { replace: true })}>{t}</button>
					{/each}
				</div>
				<Evidence {r} exportBase="/public/snapshots/{token}/export" />
			</div>
			<p class="mt-4 text-sm font-semibold">Grade {r.grade}, provisional</p>
			<a class="text-sm text-primary hover:underline" href="/methods#grades">How grades work</a>
		{:else}
			{#if demo}<div class="mb-4"><Banner>This Snapshot uses demo data from the ICURUS Demo Project. Values are real computations on stored demo inputs.</Banner></div>{/if}
			<h1 class="text-2xl font-semibold">{v.title}</h1>
			<p class="mb-4 text-sm text-muted-foreground">Version {r.version} · Shared by {v.shared_by ?? "an Owner"} on {date(v.created_at)} · Project: {r.project.name}</p>
			<div class="grid gap-6 md:grid-cols-[1fr_340px]">
				<div>
					<div class="relative aspect-[4/3] overflow-hidden rounded-lg border bg-stage">
						{#if interactive}
							<div bind:this={mapEl} class="absolute inset-0"></div>
						{:else if v.preview}
							<img src="{base}/preview.png" alt="Map of {v.title}, after checks" class="h-full w-full object-contain" />
						{/if}
					</div>
					<div class="mt-2 flex items-center gap-3 text-xs text-muted-foreground">
						{#if !interactive}<span>Static image first; interactive layers load on request.</span><Button size="sm" onclick={() => (interactive = true)}>Load interactive map</Button>{/if}
						<span class="flex-1"></span>
						<button class="text-primary hover:underline" onclick={toggleLite}>{lite ? "Lite on" : "Lite off"}</button>
					</div>
				</div>
				<div class="space-y-3 text-sm">
					<div class="flex items-start justify-between">
						<div>
							<p class="flex items-center gap-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">After checks {#if demo}<span class="rounded-full border px-1.5 normal-case">Demo data</span>{/if}</p>
							<p class="text-3xl font-semibold">{area(r.values.after_checks_km2)}</p>
						</div>
						<Grade grade={r.grade} reasons={r.reasons} onevidence={() => nav.go(`/s/${token}?etab=checks#evidence`)} size="lg" />
					</div>
					<p class="text-xs text-muted-foreground">Before checks {area(r.values.before_checks_km2)}{#if demo}<span class="ml-1 rounded-full border px-1.5">Demo data</span>{/if} · No valid data {area(r.values.no_valid_data_km2)}</p>
					<PartitionBar values={r.values} />
					{#each reasons as c (c.id)}<p class="text-xs">{c.reason}</p>{/each}
					{#if !lite}<div class="space-y-0.5">{#each r.checks as c (c.id)}<CheckRow check={c} compact />{/each}</div>{/if}
					<div class="rounded-md border p-3">
						<p class="font-semibold">Evidence</p>
						<p class="mb-2 text-xs text-muted-foreground">Data · Method · Checks · Accounting · Models · Reproduce</p>
						<Button size="sm" href="/s/{token}#evidence">Show evidence</Button>
					</div>
					<div>
						<p class="font-semibold">Periods</p>
						<p class="text-xs">{periods.map((d, i) => `${String.fromCharCode(65 + i)}: ${date(d)}`).join("  ")}</p>
						<p class="text-xs text-muted-foreground">{[...new Set(r.evidence.data.map((d) => d.collection_title))].join(", ")}</p>
						<p class="mt-2 text-xs text-muted-foreground">{[...new Set(r.evidence.licences.map((l) => l.attribution))].join(" ")}</p>
					</div>
				</div>
			</div>
			<p class="mt-8 text-center text-xs text-muted-foreground">Made with ICURUS · <a class="text-primary hover:underline" href="/">Create your own</a></p>
		{/if}
	</main>
</div>
