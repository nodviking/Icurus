<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import UploadRegions from "./UploadRegions.svelte";
	import { api, ApiError, request } from "../../api/client";
	import type { Place, Region } from "../../api/types";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { draw, type Shape } from "../stage/draw.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { area } from "../../format";

	/** WS-06 Regions: draw on the globe, upload a boundary, or find a place by name, always in this order. */
	const k = getKernel();
	const canEdit = $derived(current.canEdit);
	let q = $state(nav.ws.q ?? "");
	let places = $state<Place[] | null>(null);
	let finding = $state(false);
	let findError = $state<string | null>(null);
	let fileEl = $state<HTMLInputElement>();
	let parsed = $state<{ features: { index: number; properties: Record<string, unknown>; geometry: GeoJSON.Geometry; area_km2: number }[]; fields: string[]; name_field: string | null; file?: string } | null>(null);
	let uploadError = $state<string | null>(null);
	const selId = $derived(nav.ws.sel?.kind === "region" ? nav.ws.sel.id : null);
	const shapes: [Shape, string][] = [
		["polygon", "Polygon"],
		["rectangle", "Rectangle"],
		["circle", "Circle"]
	];

	let t: ReturnType<typeof setTimeout> | undefined;
	function onFind() {
		clearTimeout(t);
		void nav.set({ q: q.trim() || null });
		t = setTimeout(find, 450);
	}
	async function find() {
		const text = q.trim();
		if (text.length < 2) return void (places = null);
		finding = true;
		findError = null;
		try {
			places = await api.get<Place[]>(`/projects/${current.id}/places?q=${encodeURIComponent(text)}`);
			stage.candidates = places;
		} catch (e) {
			findError = e instanceof ApiError ? e.message : String(e);
		} finally {
			finding = false;
		}
	}
	$effect(() => {
		if (nav.ws.q && places === null && !finding) void find();
	});
	async function choose(p: Place) {
		const r = await api.post<Region>(`/projects/${current.id}/regions`, { name: p.name, geometry: p.geometry, source: "place", source_detail: `${p.type}${p.parent ? `, ${p.parent}` : ""} (OpenStreetMap ${p.osm})` });
		places = null;
		stage.candidates = [];
		q = "";
		await data.loadRegions();
		await nav.set({ q: null, sel: { kind: "region", id: r.id } });
	}
	async function onFile(e: Event) {
		const f = (e.target as HTMLInputElement).files?.[0];
		(e.target as HTMLInputElement).value = "";
		if (!f) return;
		uploadError = null;
		const fd = new FormData();
		fd.append("file", f);
		try {
			const body = await request<{ features: { properties: Record<string, unknown>; geometry: GeoJSON.Geometry; area_km2: number; index: number }[]; fields: string[]; name_field: string | null }>("POST", `/projects/${current.id}/regions/parse`, fd);
			if (body.features.length === 1) {
				const ft = body.features[0];
				const name = String((body.name_field && ft.properties[body.name_field]) || f.name.replace(/\.[^.]+$/, ""));
				const [r] = await api.post<Region[]>(`/projects/${current.id}/regions/batch`, { regions: [{ name, geometry: ft.geometry, source: "uploaded", source_detail: `Uploaded from ${f.name}` }] });
				await data.loadRegions();
				await nav.set({ sel: { kind: "region", id: r.id } });
			} else parsed = { ...body, file: f.name };
		} catch (err) {
			uploadError = err instanceof ApiError ? err.message : String(err);
		}
	}
	function startDraw(shape: Shape) {
		draw.start(shape);
		k.sys.notify.toast("Click to add points. Double-click or click the first point to finish.");
	}
</script>

<div class="flex h-full flex-col">
	<div class="shrink-0 space-y-2 px-4 pb-3">
		<div class="flex gap-1.5">
			<Button size="sm" variant={draw.active ? "primary" : "secondary"} onclick={() => (draw.active ? draw.cancel() : startDraw(draw.shape))} disabled={!canEdit} reason="Viewers can read and comment."><Icon name="pentagon" size={13} />Draw</Button>
			<Button size="sm" onclick={() => fileEl?.click()} disabled={!canEdit} reason="Viewers can read and comment."><Icon name="upload" size={13} />Upload</Button>
			<input bind:this={fileEl} type="file" class="hidden" accept=".geojson,.json,.kml,.zip" onchange={onFile} />
		</div>
		{#if draw.active}
			<div class="rounded-md border bg-muted/50 p-2 text-xs">
				<div class="mb-1.5 flex overflow-hidden rounded border bg-card" role="group" aria-label="Shape">
					{#each shapes as [id, label], i (id)}
						<button class="flex-1 py-1 {i ? 'border-l' : ''} {draw.shape === id ? 'bg-brand-soft font-semibold text-primary' : ''}" aria-pressed={draw.shape === id} onclick={() => draw.start(id)}>{label}</button>
					{/each}
				</div>
				<p>{draw.shape === "polygon" ? "Click to add points. Double-click or click the first point to finish." : draw.shape === "rectangle" ? "Click one corner, then the opposite corner." : "Click the centre, then a point on the edge."} Esc cancels; Backspace removes the last point.</p>
				<p class="mt-1 font-medium">Area {area(draw.area)}</p>
			</div>
		{/if}
		<div class="relative">
			<Icon name="search" size={13} class="absolute top-2.5 left-2.5 text-muted-foreground" />
			<input class="h-8 w-full rounded-md border bg-card pr-2 pl-7 text-sm" placeholder="Find a place …" aria-label="Find a place" bind:value={q} oninput={onFind} />
		</div>
		{#if uploadError}<p class="text-xs text-destructive" role="alert">{uploadError}</p>{/if}
	</div>
	<div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
		{#if places !== null || finding || findError}
			<p class="mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Matches</p>
			{#if finding}<Skeleton rows={3} height={36} />{/if}
			{#if findError}<p class="text-sm text-destructive">{findError}</p>{/if}
			{#if places && !places.length}<p class="text-sm text-muted-foreground">No place with that name. Try another spelling, or draw the Region.</p>{/if}
			{#each places ?? [] as p, i (p.osm)}
				<button class="flex w-full items-start gap-2 border-b py-2 text-left hover:bg-muted" onclick={() => choose(p)} disabled={!canEdit}>
					<span class="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] text-primary-foreground">{i + 1}</span>
					<span class="min-w-0 flex-1"><span class="block truncate text-sm font-medium">{p.name}</span><span class="block truncate text-xs text-muted-foreground">{p.type}{p.parent ? ` · ${p.parent}` : ""} · {area(p.area_km2)}</span></span>
				</button>
			{/each}
			<p class="mt-2 text-xs text-muted-foreground">Place names from the gazetteer. Nothing is picked for you.</p>
		{:else if data.regions === null}
			<Skeleton rows={3} height={36} />
		{:else if data.regions.length === 0}
			<div class="pt-4 text-sm">
				<p class="mb-2">No Regions yet. Draw one on the globe, upload a boundary, or find a place by name.</p>
				<p class="text-xs text-muted-foreground">Draw: Shift + D</p>
				<p class="text-xs text-muted-foreground">Upload: GeoJSON, KML or zipped shapefile</p>
			</div>
		{:else}
			{#each data.regions as r (r.id)}
				<button class="relative block w-full border-b py-2 pl-2 text-left {selId === r.id ? 'bg-brand-soft' : 'hover:bg-muted'}" aria-pressed={selId === r.id} onclick={() => nav.set({ sel: { kind: "region", id: r.id } })}>
					{#if selId === r.id}<span class="absolute top-0 bottom-0 left-0 w-[3px] bg-primary"></span>{/if}
					<span class="block truncate text-sm font-medium">{r.name}</span>
					<span class="block truncate text-xs text-muted-foreground">{area(r.area_km2)} · {{ drawn: "drawn", uploaded: "uploaded", place: "place name", buffer: "place name and buffer" }[r.source]} · {r.used_by.length ? `used by ${r.used_by.length}` : "not used"}</span>
				</button>
			{/each}
		{/if}
	</div>
</div>

{#if parsed}
	<UploadRegions {parsed} onclose={() => (parsed = null)} />
{/if}
