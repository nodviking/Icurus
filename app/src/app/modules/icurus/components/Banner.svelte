<script lang="ts">
	import type { Snippet } from "svelte";

	/** A persistent state on the page (ICU-IA-001 §15): demo data, offline, unverified email, intent. */
	let { kind = "info", children, actions }: { kind?: "info" | "warn" | "error"; children: Snippet; actions?: Snippet } = $props();
	const tone = { info: "border-primary/25 bg-brand-soft", warn: "border-check-warn/40 bg-warning-muted", error: "border-destructive/40 bg-destructive/10" };
</script>

<div class="flex items-center gap-3 rounded-md border px-3 py-2 text-sm {tone[kind]}" role={kind === "error" ? "alert" : "status"}>
	<div class="min-w-0 flex-1">{@render children()}</div>
	{#if actions}<div class="flex shrink-0 gap-2">{@render actions()}</div>{/if}
</div>
