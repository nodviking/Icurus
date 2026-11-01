<script lang="ts">
	import Button from "../../components/Button.svelte";
	import Banner from "../../components/Banner.svelte";
	import { api, ApiError } from "../../api/client";
	import type { Region } from "../../api/types";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ui } from "../../ui.svelte";
	import { area } from "../../format";

	/** WS-06.c Region selected; WS-06.f over the size limit. */
	let { region }: { region: Region } = $props();
	let renaming = $state(false);
	let name = $state("");
	let confirmDelete = $state(false);
	let bufferKm = $state(5);
	let error = $state<string | null>(null);
	const [w, s, e, n] = $derived(region.bbox);
	const fmt = (v: number, pos: string, neg: string) => `${Math.abs(v).toFixed(2)} ${v >= 0 ? pos : neg}`;
	const sourceText = $derived(region.source_detail || { drawn: "Drawn on the globe", uploaded: "Uploaded", place: "Place name", buffer: "Buffer" }[region.source]);

	async function rename() {
		if (!name.trim()) return;
		await api.patch(`/projects/${current.id}/regions/${region.id}`, { name });
		renaming = false;
		await data.loadRegions();
	}
	async function del() {
		await api.del(`/projects/${current.id}/regions/${region.id}`);
		await data.loadRegions();
		await nav.set({ sel: null });
	}
	async function buffer() {
		try {
			const r = await api.post<Region>(`/projects/${current.id}/regions/${region.id}/buffer`, { km: bufferKm });
			await data.loadRegions();
			await nav.set({ sel: { kind: "region", id: r.id } });
		} catch (err) {
			error = err instanceof ApiError ? err.message : String(err);
		}
	}
	function ask() {
		ui.askRegion = { id: region.id, name: region.name };
		void nav.set({ left: "threads" });
	}
</script>

<div class="space-y-4 text-sm">
	<div>
		{#if renaming}
			<form class="flex gap-1.5" onsubmit={(e) => (e.preventDefault(), rename())}>
				<input class="h-8 min-w-0 flex-1 rounded-md border bg-card px-2 text-sm" bind:value={name} aria-label="Region name" />
				<Button size="sm" variant="primary" type="submit">Save</Button>
			</form>
		{:else}
			<p class="font-semibold">{region.name}</p>
			{#if current.canEdit}<button class="text-xs text-primary hover:underline" onclick={() => ((name = region.name), (renaming = true))}>Rename</button>{/if}
		{/if}
	</div>
	<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Area</p><p>{area(region.area_km2)}</p></div>
	{#if region.over_limit}
		<Banner kind="warn">Larger than your limit of {region.limit_km2.toLocaleString("en").replace(/,/g, " ")} km² per run. Questions about it will ask you to draw a smaller Region.</Banner>
		<p class="text-xs"><span class="text-muted-foreground">Recovery:</span> split it into tiles (draw smaller Regions), or ask an Owner to raise the Project limit.</p>
	{/if}
	<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Source</p><p>{sourceText}</p></div>
	<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Used by</p><p>{region.used_by.length ? region.used_by.join(", ") : "Not used yet"}</p></div>
	<div><p class="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Extent</p><p>{fmt(s, "N", "S").split(" ")[0]} to {fmt(n, "N", "S")}, {fmt(w, "E", "W").split(" ")[0]} to {fmt(e, "E", "W")}</p></div>
	{#if current.canEdit}
		<div class="flex items-center gap-1.5">
			<label for="buf" class="text-xs text-muted-foreground">Buffer</label>
			<input id="buf" type="number" min="0.1" max="100" step="0.5" class="h-7 w-16 rounded-md border bg-card px-1.5 text-sm" bind:value={bufferKm} />
			<span class="text-xs">km</span>
			<Button size="sm" onclick={buffer}>Add buffered Region</Button>
		</div>
		{#if error}<p class="text-xs text-destructive">{error}</p>{/if}
		<div class="flex gap-2">
			<Button variant="primary" onclick={ask}>Ask about this Region</Button>
			<Button onclick={() => (confirmDelete = true)}>Delete</Button>
		</div>
		{#if confirmDelete}
			<div class="rounded-md border p-3">
				<p class="mb-2">Delete “{region.name}”? Results that used it keep their own copy of its shape.</p>
				<div class="flex gap-2"><Button size="sm" variant="danger" onclick={del}>Delete Region</Button><Button size="sm" onclick={() => (confirmDelete = false)}>Cancel</Button></div>
			</div>
		{/if}
	{/if}
</div>
