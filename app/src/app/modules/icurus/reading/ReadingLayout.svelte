<script lang="ts">
	import { getContext, type Snippet } from "svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import ReadingHeader from "./ReadingHeader.svelte";
	import AppFrame from "../shell/AppFrame.svelte";
	import StandalonePage from "../shell/StandalonePage.svelte";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";

	/**
	 * The reading grammar (IA-P1): one centred column, links, plain scroll. `width` is the 680 px
	 * text column or the 1120 px content width (ICU-WF-001 §4.3). Signed in, Home sits in the app
	 * frame beside the sidebar (`sidebar`) and every other page stands alone with a back button;
	 * signed out, under the public header with its footer. Inside the Help page (context
	 * `icurus.embedded`) only the content is drawn.
	 */
	let { width = "text", children, footer = true, sidebar = false, title }: { width?: "text" | "content" | "narrow"; children: Snippet; footer?: boolean; sidebar?: boolean; title?: string } = $props();
	const max = { narrow: "max-w-[380px]", text: "max-w-[680px]", content: "max-w-[1120px]" };
	const embedded = getContext<boolean>("icurus.embedded") ?? false;
	const framed = $derived(!!session.user && nav.match.route.area !== "AU");
	const titles: Record<string, string> = { notifications: "Notifications", settings: "Settings", status: "Service status", legal: "Legal", snapshot: "Snapshot", invite: "Invitation" };
	const heading = $derived(title ?? titles[nav.match.route.id] ?? (nav.match.route.id.startsWith("methods") ? "Methods" : "ICURUS"));
</script>

{#if embedded}
	{@render children()}
{:else if framed && sidebar}
	<AppFrame>
		<main class="flex min-w-0 flex-1 flex-col rounded-2xl border bg-background">
			<div class="flex h-9 shrink-0 justify-end" data-tauri-drag-region><WindowControls /></div>
			<div class="min-h-0 flex-1 overflow-y-auto">
				<div class="mx-auto w-full px-10 pt-3 pb-16 {max[width]}">{@render children()}</div>
			</div>
		</main>
	</AppFrame>
{:else if framed}
	<StandalonePage title={heading}>
		<div class="mx-auto w-full px-8 pt-8 pb-16 {max[width]}">{@render children()}</div>
	</StandalonePage>
{:else}
	<div class="flex h-full flex-col bg-background">
		<ReadingHeader />
		<main class="flex-1 overflow-y-auto">
			<div class="mx-auto w-full px-4 py-10 {max[width]}">{@render children()}</div>
			{#if footer}
				<footer class="mx-auto flex max-w-[1120px] flex-wrap gap-4 border-t px-4 py-6 text-xs text-muted-foreground">
					<a href="/methods" class="hover:underline">Methods</a>
					<a href="/status" class="hover:underline">Status</a>
					<a href="/legal/data-licences" class="hover:underline">Data licences</a>
					<span class="flex-1"></span>
					<span>Every number is computed, never generated.</span>
				</footer>
			{/if}
		</main>
	</div>
{/if}
