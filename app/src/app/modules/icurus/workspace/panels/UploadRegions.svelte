<script lang="ts">
	import { untrack } from "svelte";
	import Dialog from "../../components/Dialog.svelte";
	import Button from "../../components/Button.svelte";
	import { api, ApiError } from "../../api/client";
	import type { Region } from "../../api/types";
	import { data } from "../data.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { area } from "../../format";

	/** WS-06.e Upload with several features: choose features, name field, and one Region each or merged. */
	type Feature = { index: number; properties: Record<string, unknown>; geometry: GeoJSON.Geometry; area_km2: number };
	let { parsed, onclose }: { parsed: { features: Feature[]; fields: string[]; name_field: string | null; file?: string }; onclose: () => void } = $props();
	let checked = $state<Record<number, boolean>>({});
	// the dialog is created for one parsed file, so its initial field is read once
	let field = $state(untrack(() => parsed.name_field ?? parsed.fields[0] ?? ""));
	let merge = $state(false);
	let busy = $state(false);
	let error = $state<string | null>(null);
	const name = (f: Feature) => String(f.properties[field] ?? `Feature ${f.index + 1}`);
	const chosen = $derived(parsed.features.filter((f) => checked[f.index]));
	async function add() {
		busy = true;
		error = null;
		try {
			const out = await api.post<Region[]>(`/projects/${current.id}/regions/batch`, {
				regions: chosen.map((f) => ({ name: name(f), geometry: f.geometry, source: "uploaded", source_detail: `Uploaded from ${parsed.file ?? "a file"}` })),
				merge,
				merged_name: chosen.map(name).join(" and ").slice(0, 120)
			});
			await data.loadRegions();
			onclose();
			await nav.set({ sel: { kind: "region", id: out[0].id } });
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
	const n = $derived(merge ? (chosen.length ? 1 : 0) : chosen.length);
</script>

<Dialog open title="Add Regions from {parsed.file ?? 'the file'}" {onclose} width={520}>
	<div class="mb-3 flex items-center gap-2 text-sm">
		<label for="nf" class="text-xs text-muted-foreground">Name from field</label>
		<select id="nf" class="h-8 rounded-md border bg-card px-2 text-sm" bind:value={field}>{#each parsed.fields as f (f)}<option value={f}>{f}</option>{/each}</select>
	</div>
	<div class="max-h-64 overflow-y-auto rounded-md border">
		{#each parsed.features as f (f.index)}
			<label class="flex items-center gap-2 border-b px-3 py-1.5 text-sm last:border-0"><input type="checkbox" bind:checked={checked[f.index]} /><span class="flex-1">{name(f)}</span><span class="text-xs text-muted-foreground">{area(f.area_km2)}</span></label>
		{/each}
	</div>
	<fieldset class="mt-3 flex gap-4 text-sm">
		<label class="flex items-center gap-1.5"><input type="radio" bind:group={merge} value={false} />One Region per feature</label>
		<label class="flex items-center gap-1.5"><input type="radio" bind:group={merge} value={true} />Merge into one Region</label>
	</fieldset>
	{#if error}<p class="mt-2 text-sm text-destructive">{error}</p>{/if}
	{#snippet actions()}
		<Button onclick={onclose}>Cancel</Button>
		<Button variant="primary" onclick={add} disabled={!n || busy}>Add {n} Region{n === 1 ? "" : "s"}</Button>
	{/snippet}
</Dialog>
