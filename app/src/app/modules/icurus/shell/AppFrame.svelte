<script lang="ts">
	import type { Snippet } from "svelte";
	import AppSidebar from "./AppSidebar.svelte";
	import SearchDialog from "./SearchDialog.svelte";
	import Resizer from "../components/Resizer.svelte";
	import { panes } from "./panes.svelte";

	/**
	 * The window of a signed-in user: a dark frame holding the sidebar and the page, each a rounded
	 * pane, with draggable gaps between them. `panel` replaces the sidebar's navigation with a
	 * workspace panel (Results, Layers, Catalogue …), which has its own remembered width.
	 */
	let { children, panel }: { children: Snippet; panel?: Snippet } = $props();
	const which = $derived(panel ? "sidebarPanel" : "sidebar");
	const showSide = $derived(!!panel || !panes.rail);
</script>

<div class="flex h-full w-full bg-frame p-1.5 text-foreground">
	<div class="h-full shrink-0" style:width={showSide ? `${panes[which]}px` : undefined}>
		{#if panel}{@render panel()}{:else}<AppSidebar />{/if}
	</div>
	{#if showSide}
		<Resizer label="Resize sidebar" onresize={(d) => panes.resize(which, panes[which] + d)} onend={() => panes.save()} onreset={() => panes.reset(which)} />
	{:else}
		<div class="w-1.5 shrink-0"></div>
	{/if}
	<div class="flex min-w-0 flex-1">{@render children()}</div>
</div>
<SearchDialog />
