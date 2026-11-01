<script lang="ts">
	import Logo from "../components/Logo.svelte";
	import Banner from "../components/Banner.svelte";
	import Tbd from "../components/Tbd.svelte";
	import { current } from "./project.svelte";

	/** WS-01.f On phones the workspace is read-only (DQ-8): Results, Paper reading and Comments. */
	let tab = $state<"results" | "paper" | "comments">("results");
</script>

<div class="flex h-full flex-col bg-background">
	<header class="flex h-12 items-center gap-2 border-b px-3"><Logo size={20} /><span class="truncate font-semibold">{current.project?.name ?? ""}</span></header>
	<div class="p-3"><Banner>Open on a larger screen to ask, run or edit.</Banner></div>
	<div class="flex gap-4 border-b px-3 text-sm" role="tablist">
		{#each ["results", "paper", "comments"] as const as t (t)}
			<button role="tab" aria-selected={tab === t} class="py-2 capitalize {tab === t ? 'border-b-2 border-primary font-semibold' : 'text-muted-foreground'}" onclick={() => (tab = t)}>{t}</button>
		{/each}
	</div>
	<div class="p-3"><Tbd label="Phone {tab} (WS-01.f) arrives in M4." /></div>
</div>
