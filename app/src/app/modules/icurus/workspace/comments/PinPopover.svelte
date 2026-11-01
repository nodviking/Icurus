<script lang="ts">
	import Button from "../../components/Button.svelte";
	import CommentThreads from "./CommentThreads.svelte";
	import { comments } from "./comments.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { stage } from "../stage/stage-state.svelte";
	import { ui } from "../../ui.svelte";
	import { coords } from "../../format";

	/** WS-12.b A Comment pinned to a point: the coordinates and the camera are stored with it. */
	let text = $state("");
	const draftAt = $derived(stage.pinDraft);
	const open = $derived(nav.ws.comment ? comments.all?.find((c) => c.id === nav.ws.comment && c.anchor === "point") : null);
	async function save(e: SubmitEvent) {
		e.preventDefault();
		if (!draftAt || !text.trim()) return;
		const m = stage.map;
		const c = m?.getCenter();
		const cam = m && c ? { lon: c.lng, lat: c.lat, zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() } : null;
		const out = await comments.add({ text, anchor: "point", lon: draftAt[0], lat: draftAt[1], cam });
		text = "";
		stage.pinDraft = null;
		ui.tool = "select";
		await nav.set({ comment: out.id });
	}
	// opening a pinned Comment (for example from a notification) flies to its saved view
	let flown = "";
	$effect(() => {
		if (open && open.cam && stage.map && flown !== open.id) {
			flown = open.id;
			stage.map.flyTo({ center: [open.cam.lon, open.cam.lat], zoom: open.cam.zoom, bearing: open.cam.bearing, pitch: open.cam.pitch });
		}
	});
</script>

{#if draftAt}
	<form class="absolute top-14 left-1/2 z-30 w-80 -translate-x-1/2 rounded-lg border bg-popover p-3 text-sm shadow-lg" onsubmit={save}>
		<p class="mb-1 text-xs text-muted-foreground">{coords(draftAt[1], draftAt[0])} N, E · camera saved</p>
		<!-- svelte-ignore a11y_autofocus -->
		<textarea class="w-full resize-none rounded-md border bg-card p-2" rows="3" placeholder="What do you see here?" aria-label="Comment" bind:value={text} autofocus></textarea>
		<div class="mt-2 flex justify-end gap-2"><Button size="sm" onclick={() => (stage.pinDraft = null)}>Cancel</Button><Button size="sm" variant="primary" type="submit">Comment</Button></div>
	</form>
{:else if open}
	<div class="absolute top-14 right-3 z-30 w-80 rounded-lg border bg-popover p-3 shadow-lg">
		<div class="mb-1 flex items-center"><p class="flex-1 text-xs text-muted-foreground">{coords(open.lat!, open.lon!)} N, E</p><button class="text-xs text-muted-foreground" aria-label="Close" onclick={() => nav.set({ comment: null })}>✕</button></div>
		<CommentThreads anchor="point" />
	</div>
{/if}
