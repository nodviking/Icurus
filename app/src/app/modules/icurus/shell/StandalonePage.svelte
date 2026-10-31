<script lang="ts">
	import type { Snippet } from "svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import SearchDialog from "./SearchDialog.svelte";
	import { back } from "./back.svelte";

	/**
	 * A page on its own, without the sidebar: one rounded pane with a back button at the top left
	 * (past the macOS traffic lights), a title and the window controls. `to` overrides where back
	 * goes; otherwise it returns to the last Home or Project view.
	 */
	let { title, to, tabs, children }: { title: string; to?: string; tabs?: Snippet; children: Snippet } = $props();
</script>

<div class="flex h-full w-full bg-frame p-1.5 text-foreground">
	<main class="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border bg-background">
		<header class="flex h-12 shrink-0 items-center gap-2 pr-1" style:padding-left="calc(var(--fw-titlebar-inset, 0px) + 10px)" data-tauri-drag-region>
			<button class="flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Back" title="Back" onclick={() => back.go(to)}>
				<Icon name="arrow-left" size={17} />
			</button>
			<span class="min-w-0 truncate text-[14px] font-medium" data-tauri-drag-region>{title}</span>
			<span class="h-full flex-1" data-tauri-drag-region></span>
			<WindowControls />
		</header>
		{#if tabs}<div class="shrink-0 border-b px-4">{@render tabs()}</div>{:else}<div class="shrink-0 border-b"></div>{/if}
		<div class="min-h-0 flex-1 overflow-y-auto">{@render children()}</div>
	</main>
</div>
<SearchDialog />
