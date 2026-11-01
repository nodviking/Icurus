<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import JobLog from "./drawer/JobLog.svelte";
	import { api } from "../api/client";
	import { jobs } from "./jobs.svelte";
	import { current } from "./project.svelte";
	import { nav } from "../nav/nav.svelte";

	/**
	 * WS-15.a Jobs: what is running in this Project, with progress and recent outcomes, and the job
	 * log (WS-05.e) of the job you pick, every step, retry, cache hit and check with timings.
	 */
	let el = $state<HTMLDivElement>();
	let picked = $state<string | null>(null);
	const shown = $derived(jobs.list.slice(0, 8));
	const openId = $derived(picked ?? shown[0]?.id ?? null);
	$effect(() => {
		const away = (e: PointerEvent) => !el?.contains(e.target as Node) && (jobs.popover = false);
		const esc = (e: KeyboardEvent) => e.key === "Escape" && (jobs.popover = false);
		setTimeout(() => window.addEventListener("pointerdown", away), 0);
		window.addEventListener("keydown", esc);
		return () => (window.removeEventListener("pointerdown", away), window.removeEventListener("keydown", esc));
	});
	const words = { queued: "Waiting", running: "Running", checking: "Checking", done: "Ready", failed: "Failed", cancelled: "Cancelled" };
	const live = (s: string) => s === "running" || s === "checking" || s === "queued";
</script>

<div bind:this={el} class="absolute top-12 right-4 z-40 flex max-h-[70vh] w-[460px] flex-col rounded-xl border bg-popover text-sm shadow-xl" role="dialog" aria-label="Jobs">
	<p class="shrink-0 border-b px-3 py-2.5 text-[13px] font-medium">Jobs</p>
	<div class="min-h-0 flex-1 overflow-y-auto p-1.5">
		{#each shown as j (j.id)}
			{@const on = j.id === openId}
			<div class="rounded-lg {on ? 'bg-muted/60' : 'hover:bg-muted/40'}">
				<button class="flex w-full items-center gap-2 px-2.5 py-2 text-left" aria-expanded={on} onclick={() => (picked = on ? "" : j.id)}>
					<Icon name={on ? "chevron-down" : "chevron-right"} size={14} class="shrink-0 text-muted-foreground" />
					<span class="min-w-0 flex-1 truncate">{j.title}</span>
					<span class="text-xs {j.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}">{words[j.status]}</span>
				</button>
				{#if live(j.status)}<span class="mx-2.5 mb-2 block h-1 overflow-hidden rounded bg-muted"><span class="block h-full bg-primary" style:width="{Math.round(j.progress * 100)}%"></span></span>{/if}
				{#if on}
					<div class="px-2.5 pb-2.5">
						<div class="mb-2 flex gap-3 text-xs">
							{#if j.result_id}<button class="text-primary hover:underline" onclick={() => (nav.set({ sel: { kind: "result", id: j.result_id! } }), (jobs.popover = false))}>Open the Result</button>{/if}
							{#if live(j.status)}<button class="text-primary hover:underline" onclick={() => api.post(`/projects/${current.id}/jobs/${j.id}/cancel`)}>Cancel</button>{/if}
						</div>
						<div class="max-h-64 overflow-y-auto rounded-lg border bg-background p-2.5"><JobLog jobId={j.id} /></div>
					</div>
				{/if}
			</div>
		{:else}
			<p class="flex items-center gap-2 px-2.5 py-3 text-muted-foreground"><Icon name="check" size={14} />No jobs yet. Runs appear here with their log.</p>
		{/each}
	</div>
</div>
