<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { api, ApiError } from "../../api/client";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { date, share } from "../../format";

	/** WS-08 Catalogue: collections with licences (R-19), scene search for a Region, preview, Add as Layer. */
	const k = getKernel();
	interface Coll {
		id: string;
		title: string;
		provider: string;
		kind: string;
		resolution_m?: number;
		revisit?: string;
		span?: string;
		licence?: string;
		attribution?: string;
		bands?: Record<string, string>;
		access?: string;
		searchable?: boolean;
		read_only?: boolean;
	}
	interface Scene {
		date: string;
		item: string;
		platform: string;
		tile: string | null;
		baseline: string | null;
		cloud: number | null;
		cloud_region: number | null;
		coverage: number | null;
		preview: Record<"true" | "false" | "cloud", string>;
	}
	let cols = $state<{ public: Coll[]; yours: Coll[] } | null>(null);
	let q = $state("");
	let window = $state(`${new Date().getFullYear() - 1}-10-01/${new Date().getFullYear() - 1}-11-15`);
	let maxCloud = $state(20);
	let sort = $state<"clearest" | "newest">("clearest");
	let scenes = $state<Scene[] | null>(null);
	let note = $state<string | null>(null);
	let searching = $state(false);
	let error = $state<string | null>(null);
	let mode = $state<"true" | "false" | "cloud">("true");
	$effect(() => {
		if (current.id) void api.get<{ public: Coll[]; yours: Coll[] }>(`/projects/${current.id}/catalogue`).then((x) => (cols = x));
	});
	const chosen = $derived(cols?.public.find((c) => c.id === nav.ws.q) ?? null);
	const region = $derived(nav.ws.sel?.kind === "region" ? data.region(nav.ws.sel.id) : null);
	const groups = $derived.by(() => {
		const g = new Map<string, Coll[]>();
		for (const c of [...(cols?.public ?? []), ...(cols?.yours ?? [])]) if (!q || `${c.title} ${c.provider} ${c.kind}`.toLowerCase().includes(q.toLowerCase())) g.set(c.kind, [...(g.get(c.kind) ?? []), c]);
		return [...g.entries()];
	});
	async function search() {
		if (!chosen || !region) return;
		searching = true;
		error = null;
		scenes = null;
		try {
			const r = await api.post<{ scenes: Scene[]; note: string | null }>(`/projects/${current.id}/catalogue/scenes`, { collection: chosen.id, region_id: region.id, window, max_cloud: maxCloud, sort });
			scenes = r.scenes;
			note = r.note;
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			searching = false;
		}
	}
	$effect(() => {
		if (chosen && region) void search();
	});
	const previewing = $derived(scenes?.find((s) => s.item === nav.ws.preview) ?? null);
	$effect(() => {
		stage.previewUrl = previewing ? data.tileUrl(previewing.preview[mode]) : null;
		return () => (stage.previewUrl = null);
	});
	async function addLayer(s: Scene) {
		const l = await api.post<{ id: string }>(`/projects/${current.id}/catalogue/layers`, { collection: chosen!.id, item_id: s.item, date: s.date, mode });
		await data.loadLayers();
		await nav.set({ preview: null });
		k.sys.notify.toast("Added to Layers");
		await nav.set({ layers: [l.id, ...(nav.ws.layers ?? [])] });
	}
</script>

<div class="flex h-full flex-col">
	{#if !chosen}
		<div class="shrink-0 px-4 pb-3"><input class="h-8 w-full rounded-md border bg-card px-2.5 text-sm" placeholder="Search collections …" aria-label="Search collections" bind:value={q} /></div>
		<div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4 text-sm">
			{#if !cols}<Skeleton rows={6} height={34} />{:else}
				{#each groups as [kind, list] (kind)}
					<p class="mt-3 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{kind}</p>
					{#each list as c (c.id)}
						<button class="block w-full border-b py-2 text-left hover:bg-muted disabled:opacity-60" disabled={!c.searchable} title={c.searchable ? undefined : "Used by the checks; not searched scene by scene"} onclick={() => nav.set({ q: c.id })}>
							<span class="block font-medium">{c.title}</span>
							<span class="block text-xs text-muted-foreground">{c.read_only ? `${c.provider} · read only` : `${c.resolution_m} m · ${c.revisit} · ${c.span}`}</span>
						</button>
					{/each}
				{/each}
			{/if}
		</div>
	{:else}
		<div class="shrink-0 px-4 pb-2">
			<button class="text-sm text-primary hover:underline" onclick={() => nav.set({ q: null, preview: null })}>‹ {chosen.title}</button>
			<p class="text-xs text-muted-foreground">{chosen.provider} · {chosen.access} · licence: {chosen.licence} · <a class="text-primary hover:underline" href="/methods/data/{chosen.id}">Methods page</a></p>
		</div>
		<div class="shrink-0 space-y-2 border-b px-4 pb-3 text-sm">
			<div class="flex flex-wrap items-end gap-2">
				<div><p class="text-[10px] text-muted-foreground">REGION</p>{#if region}<span class="rounded-full border px-2 py-0.5 text-xs">{region.name}</span>{:else}<Button size="sm" onclick={() => nav.set({ left: "regions" })}>Choose a Region</Button>{/if}</div>
				<label class="text-[10px] text-muted-foreground">WINDOW<input class="block h-7 w-56 rounded border bg-card px-1.5 text-xs text-foreground" bind:value={window} onchange={search} /></label>
				<label class="text-[10px] text-muted-foreground">MAX CLOUD OVER REGION<input type="number" min="0" max="100" class="block h-7 w-20 rounded border bg-card px-1.5 text-xs text-foreground" bind:value={maxCloud} onchange={search} /></label>
				<label class="text-[10px] text-muted-foreground">SORT<select class="block h-7 rounded border bg-card px-1 text-xs text-foreground" bind:value={sort} onchange={search}><option value="clearest">Clearest</option><option value="newest">Newest</option></select></label>
			</div>
			<p class="text-xs text-muted-foreground">Cloud is measured over your Region, not the whole scene.</p>
		</div>
		<div class="min-h-0 flex-1 overflow-y-auto px-4 py-2 text-sm">
			{#if !region}
				<p class="text-muted-foreground">Select a Region to find scenes over it.</p>
			{:else if searching}
				<Skeleton rows={4} height={44} />
			{:else if error}
				<p class="text-destructive">{error}</p>
			{:else if scenes && !scenes.length}
				<p>{note}</p><p class="text-xs text-muted-foreground">Widen the window, raise the cloud limit, or use radar (Sentinel-1).</p>
			{:else}
				{#each scenes ?? [] as s (s.item)}
					<div class="flex items-start gap-3 border-b py-2 {nav.ws.preview === s.item ? 'bg-brand-soft' : ''}">
						<div class="min-w-0 flex-1">
							<p class="font-medium">{date(s.date)}</p>
							<p class="text-xs text-muted-foreground">{s.platform}{s.tile ? ` · tile T${s.tile}` : ""}{s.baseline ? ` · baseline ${s.baseline}` : ""}</p>
							<p class="text-xs">Cloud over Region {s.cloud_region != null ? share(s.cloud_region) : "–"} · covers {s.coverage != null ? share(s.coverage) : "–"} of Region</p>
						</div>
						<Button size="sm" onclick={() => nav.set({ preview: nav.ws.preview === s.item ? null : s.item })}>{nav.ws.preview === s.item ? "Close preview" : "Preview"}</Button>
						<Button size="sm" onclick={() => addLayer(s)} disabled={!current.canEdit}>Add as Layer</Button>
					</div>
				{/each}
			{/if}
			{#if previewing}
				<div class="mt-3 rounded-md border p-2">
					<p class="mb-1 font-semibold">Preview · {date(previewing.date)}</p>
					<div class="flex overflow-hidden rounded border text-xs" role="group">
						{#each [["true", "True colour"], ["false", "False colour"], ["cloud", "Cloud mask"]] as [id, label], i (id)}<button class="flex-1 py-1 {i ? 'border-l' : ''} {mode === id ? 'bg-brand-soft font-semibold' : ''}" aria-pressed={mode === id} onclick={() => (mode = id as typeof mode)}>{label}</button>{/each}
					</div>
				</div>
			{/if}
		</div>
	{/if}
</div>
