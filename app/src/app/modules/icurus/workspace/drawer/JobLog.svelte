<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import Button from "../../components/Button.svelte";
	import { jobs } from "../jobs.svelte";

	/** WS-05.e Job log: every step, retry, cache hit and check, with timings. */
	let { resultId = null, jobId = null }: { resultId?: string | null; jobId?: string | null } = $props();
	const k = getKernel();
	const job = $derived(jobId ? jobs.list.find((j) => j.id === jobId) : resultId ? jobs.list.find((j) => j.result_id === resultId) : jobs.list[0]);
	const lines = $derived((job?.log ?? []).filter((e) => e.type !== "step_started"));
	function text(e: Record<string, unknown>) {
		if (e.type === "step_finished") return `${e.title}${e.cached ? " (cached)" : ""} · ${e.seconds} s`;
		if (e.type === "check_finished") {
			const c = e.check as { id: string; status: string; reason: string };
			return `${c.id} ${c.status.replace("_", " ")}: ${c.reason}`;
		}
		if (e.type === "layer_ready") return `Layer ready: ${e.layer}`;
		if (e.type === "error") return `Error: ${e.message}${e.recovery ? ` · ${e.recovery}` : ""}`;
		return String(e.type);
	}
	async function copy() {
		await navigator.clipboard.writeText(lines.map((e) => `${String(e.t ?? "").padStart(6)} ${text(e)}`).join("\n"));
		k.sys.notify.toast("Log copied");
	}
</script>

{#if !job}
	<p class="text-sm text-muted-foreground">No run yet for this selection.</p>
{:else}
	<div class="mb-2 flex items-center gap-3 text-xs text-muted-foreground">
		<span>Job {job.id} · {job.title} · {job.status}{job.created_at ? ` · started ${new Date(job.created_at).toLocaleTimeString()}` : ""}</span>
		<span class="flex-1"></span>
		<Button size="sm" onclick={copy}>Copy log</Button>
	</div>
	<ol class="space-y-0.5 font-mono text-xs">
		{#each lines as e, i (i)}<li class="flex gap-3 {e.type === 'error' ? 'text-destructive' : ''}"><span class="w-12 shrink-0 text-right text-muted-foreground">{e.t ?? ""}s</span><span>{text(e)}</span></li>{/each}
	</ol>
{/if}
