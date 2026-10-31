<script lang="ts">
	import Button from "../../components/Button.svelte";
	import { api, ApiError } from "../../api/client";
	import type { PlanView } from "../../api/types";
	import { current } from "../project.svelte";
	import { data } from "../data.svelte";
	import { draw } from "../stage/draw.svelte";
	import { ui } from "../../ui.svelte";
	import { area } from "../../format";

	/**
	 * WS-02.f Changing an assumption: one assumption, anchored to its row; the consequence is stated
	 * before applying; Apply rewrites the plan as a new draft (T3: two interactions).
	 */
	let { plan, field, text, anchor, onclose, onapplied }: { plan: PlanView; field: string; text: string; anchor: DOMRect; onclose: () => void; onapplied: (p: PlanView) => void } = $props();
	const a = $derived(plan.assumptions.find((x) => x.field === field) as { value: unknown; base_region?: string } | undefined);
	let mode = $state<"boundary" | "buffer" | "draw">("buffer");
	let km = $state(5);
	let value = $state<string | number>("");
	let error = $state<string | null>(null);
	let busy = $state(false);
	let el = $state<HTMLDivElement>();
	$effect(() => {
		if (field === "buffer_km") km = Number(a?.value ?? 5) || 5;
		else value = (a?.value as string | number) ?? "";
	});
	const base = $derived(a?.base_region ? data.region(a.base_region) : null);
	const consequence = $derived.by(() => {
		if (field !== "buffer_km" || !base) return null;
		if (mode === "boundary") return `Region area becomes ${area(base.area_km2)}`;
		if (mode === "buffer") {
			// a quick estimate: the exact buffered area comes back with the new plan
			const r = Math.sqrt(base.area_km2 / Math.PI) + km;
			return `Region area becomes about ${area(Math.PI * r * r)}`;
		}
		return "You draw the Region; planning resumes when the shape is finished.";
	});
	const left = $derived(Math.max(8, Math.min(anchor.left - 200, window.innerWidth - 320)));
	const top = $derived(Math.min(anchor.bottom + 6, window.innerHeight - 280));
	$effect(() => {
		const away = (e: PointerEvent) => !el?.contains(e.target as Node) && onclose();
		const esc = (e: KeyboardEvent) => e.key === "Escape" && (e.stopPropagation(), onclose());
		setTimeout(() => window.addEventListener("pointerdown", away), 0);
		window.addEventListener("keydown", esc, true);
		return () => (window.removeEventListener("pointerdown", away), window.removeEventListener("keydown", esc, true));
	});
	async function apply() {
		if (field === "buffer_km" && mode === "draw") {
			onclose();
			draw.start("polygon");
			ui.tool = "draw";
			return;
		}
		busy = true;
		error = null;
		try {
			const v = field === "buffer_km" ? (mode === "boundary" ? 0 : km) : field === "season" ? String(value) : Number(value);
			onapplied(await api.post<PlanView>(`/projects/${current.id}/plans/${plan.id}/assumption`, { field, value: v }));
		} catch (e) {
			error = e instanceof ApiError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
	const seasons = [
		["post_monsoon", "Post-monsoon (1 Oct to 15 Nov)"],
		["summer", "Summer (1 Jun to 31 Aug)"],
		["monsoon", "Monsoon (1 Jul to 15 Sep)"],
		["spring", "Spring (1 Mar to 15 May)"],
		["dry", "Dry season (1 Feb to 15 Apr)"],
		["winter", "Winter (1 Jan to 28 Feb)"]
	];
</script>

<div bind:this={el} role="dialog" aria-label="Change assumption" tabindex="-1" class="fixed z-50 w-[300px] rounded-lg border bg-popover p-3 text-sm shadow-lg" style:left="{left}px" style:top="{top}px">
	<p class="mb-2 font-semibold">{text.replace(" (set by you)", "")}</p>
	{#if field === "buffer_km"}
		<fieldset class="space-y-1">
			<label class="flex items-center gap-2"><input type="radio" bind:group={mode} value="boundary" />{base?.name ?? "The place"} boundary only</label>
			<label class="flex items-center gap-2"><input type="radio" bind:group={mode} value="buffer" />Buffer <input type="number" min="0.5" max="50" step="0.5" class="h-7 w-16 rounded border bg-card px-1" bind:value={km} disabled={mode !== "buffer"} aria-label="Buffer distance" /> km</label>
			<label class="flex items-center gap-2"><input type="radio" bind:group={mode} value="draw" />Draw my own</label>
		</fieldset>
		{#if consequence}<p class="mt-2 text-xs text-muted-foreground">{consequence}</p>{/if}
	{:else if field === "season"}
		<select class="h-8 w-full rounded-md border bg-card px-2" bind:value aria-label="Season">{#each seasons as [id, label] (id)}<option value={id}>{label}</option>{/each}</select>
	{:else}
		<label class="text-xs text-muted-foreground" for="av">{field === "max_cloud" ? "Cloud limit, per cent (0 to 100)" : "Threshold (0 to 1)"}</label>
		<input id="av" type="number" class="h-8 w-full rounded-md border bg-card px-2" min="0" max={field === "max_cloud" ? 100 : 1} step={field === "max_cloud" ? 5 : 0.01} bind:value />
	{/if}
	{#if error}<p class="mt-2 text-xs text-destructive">{error}</p>{/if}
	<div class="mt-3 flex justify-end gap-2"><Button size="sm" onclick={onclose}>Cancel</Button><Button size="sm" variant="primary" onclick={apply} disabled={busy}>Apply</Button></div>
	<p class="mt-2 text-[10px] text-muted-foreground">The plan is rewritten as a draft; nothing runs until you press Run.</p>
</div>
