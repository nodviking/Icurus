<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import type { Check } from "../api/types";
	import { share } from "../format";

	/** One Confounder check: icon plus word, never colour alone (ICU-IA-001 §10.2, §18). */
	let { check, active = false, onclick, compact = false }: { check: Check; active?: boolean; onclick?: () => void; compact?: boolean } = $props();
	const look = {
		pass: { icon: "check", word: "Pass", cls: "text-check-pass" },
		warn: { icon: "triangle-alert", word: "Warning", cls: "text-check-warn" },
		fail: { icon: "circle-x", word: "Fail", cls: "text-check-fail" },
		not_applicable: { icon: "minus", word: "Not applicable", cls: "text-check-muted" },
		could_not_run: { icon: "circle-help", word: "Could not run", cls: "text-check-fail" }
	} as const;
	const l = $derived(look[check.status]);
	const short = $derived(check.name.split(" ")[0].replace(/,$/, ""));
	const figure = $derived.by(() => {
		const d = check.detail as Record<string, number>;
		if (check.id === "CC-3" && d.days != null) return `${d.days} days`;
		if (check.id === "CC-5" && d.coverage != null) return share(d.coverage);
		if (check.status === "not_applicable" || check.status === "could_not_run") return "";
		if (check.affected_share != null && ["CC-1", "CC-2", "CC-6"].includes(check.id)) return share(check.affected_share);
		return "";
	});
</script>

{#snippet body()}
	<Icon name={l.icon} size={13} class={l.cls} />
	<span class="font-medium">{check.id}</span>
	<span class="min-w-0 flex-1 truncate">{compact ? short : check.name}</span>
	<span class="shrink-0 text-xs text-muted-foreground">{l.word}{figure ? ` · ${figure}` : ""}</span>
{/snippet}

{#if onclick}
	<button type="button" class="flex w-full items-center gap-2 rounded px-1.5 py-1 text-left text-sm hover:bg-muted {active ? 'bg-brand-soft' : ''}" aria-pressed={active} {onclick}>{@render body()}</button>
{:else}
	<div class="flex w-full items-center gap-2 px-1.5 py-1 text-sm">{@render body()}</div>
{/if}
