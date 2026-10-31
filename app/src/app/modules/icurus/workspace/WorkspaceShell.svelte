<script lang="ts">
	import AppFrame from "../shell/AppFrame.svelte";
	import StandalonePage from "../shell/StandalonePage.svelte";
	import Resizer from "../components/Resizer.svelte";
	import LeftPanel from "./LeftPanel.svelte";
	import ChatPane from "./ChatPane.svelte";
	import RightPane from "./RightPane.svelte";
	import ShareDialog from "./ShareDialog.svelte";
	import PaperFocus from "./paper/PaperFocus.svelte";
	import ProjectSettings from "./settings/ProjectSettings.svelte";
	import ToolEditor from "./tools/ToolEditor.svelte";
	import RequestAccess from "./RequestAccess.svelte";
	import PhoneFallback from "./PhoneFallback.svelte";
	import System from "../reading/pages/System.svelte";
	import { nav } from "../nav/nav.svelte";
	import { current } from "./project.svelte";
	import { data } from "./data.svelte";
	import { threads } from "./threads.svelte";
	import { answers } from "./answers.svelte";
	import { comments } from "./comments/comments.svelte";
	import { viewport } from "./viewport.svelte";
	import { panes } from "../shell/panes.svelte";
	import { back } from "../shell/back.svelte";
	import { closeRight, mapInPane, rightOpen, toggleMap } from "./rightpane";

	/**
	 * The workspace: sidebar, chat and, when something needs it, the map pane. Every gap between
	 * them can be dragged. What each pane shows is the URL. Paper focus, Project settings and the
	 * Tool editor open as standalone pages.
	 *
	 * The chat keeps its working width whatever the panes want. As the window narrows, the right
	 * pane gives way first, then the sidebar shrinks to its rail, and at the narrowest the right
	 * pane opens over the chat with a way back.
	 */
	let { projectId }: { projectId: string } = $props();
	$effect(() => void current.open(projectId));
	$effect(() => {
		data.open(projectId);
		threads.reset(projectId);
		answers.reset(projectId);
		comments.open(projectId);
	});
	$effect(() => () => data.close());

	const ws = $derived(nav.ws);
	const routeId = $derived(nav.match.route.id);
	const onCanvas = $derived(nav.isCanvas);
	const panel = $derived(onCanvas && !!ws.left && ws.left !== "threads");
	const right = $derived(onCanvas && rightOpen(ws));
	// Paper focus, Project settings and the Tool editor stand alone; back returns to this Project's canvas
	const standaloneTitle = $derived(routeId === "project.paper" ? "Paper" : routeId === "project.settings" ? "Project settings" : "Tool");
	// the personal workspace has no page of its own: its canvas is /chat
	$effect(() => {
		if (current.project?.personal && current.id === projectId && routeId !== "chat") void nav.go(`/chat${nav.url.search}`, { replace: true });
	});

	// New Chat from outside the canvas arrives as /chat?new=1, in place of that address
	let opening = false;
	$effect(() => {
		if (nav.url.searchParams.get("new") === "1" && onCanvas && threads.ready && !opening) {
			opening = true;
			void threads.newThread({ replace: true }).finally(() => (opening = false));
		}
	});
	// the open conversation is remembered per Project; opening or reloading it without one in the address reopens that
	const openThread = $derived(ws.thread?.split(".")[0] ?? null);
	let restoredFor: string | null = null;
	$effect(() => {
		const pid = projectId;
		if (openThread) {
			threads.remember(pid, openThread);
			restoredFor = pid;
			return;
		}
		if (!onCanvas || threads.list === null || restoredFor === pid || nav.url.searchParams.has("new") || nav.url.searchParams.has("ask")) return;
		restoredFor = pid;
		const last = threads.lastActive(pid);
		if (last) void nav.set({ thread: last }, { replace: true });
	});
	// nothing of a conversation stays on screen after leaving it
	let shownThread: string | null | undefined;
	$effect(() => {
		const id = openThread;
		if (shownThread !== undefined && shownThread !== id) threads.clearWork();
		shownThread = id;
	});

	const MIN_CHAT = 440;
	const MIN_RIGHT = 360;
	const FRAME = 12 + 6 + 6; // the frame's padding and the two gaps between panes
	const RAIL = 56;
	const sideWidth = $derived(panel ? panes.sidebarPanel : panes.collapsed ? RAIL : panes.sidebar);
	$effect(() => {
		panes.forcedRail = onCanvas && right && !panel && viewport.width < sideWidth + FRAME + MIN_CHAT + MIN_RIGHT;
	});
	const roomForRight = $derived(viewport.width - (panel ? panes.sidebarPanel : panes.rail ? RAIL : panes.sidebar) - FRAME - MIN_CHAT);
	const stacked = $derived(right && roomForRight < MIN_RIGHT);
	const rightWidth = $derived(Math.min(panes.right, roomForRight));
	const canvasHref = $derived(back.to.startsWith(`/projects/${projectId}`) ? back.to : nav.projectHref(projectId));
</script>

{#snippet leftPanel()}<LeftPanel />{/snippet}

{#if current.error?.status === 403}
	<RequestAccess {projectId} />
{:else if current.error?.status === 404}
	<System kind="notfound" />
{:else if current.error}
	<System kind="error" traceId={current.error.traceId} onretry={() => ((current.id = null), current.open(projectId))} />
{:else if viewport.tier === "phone"}
	<PhoneFallback />
{:else}
	{#if !onCanvas}
		<StandalonePage title={standaloneTitle} to={canvasHref}>
			<div class="flex h-full min-h-0">
				{#if routeId === "project.paper"}
					<PaperFocus />
				{:else if routeId === "project.settings"}
					<ProjectSettings section={nav.match.params.section} />
				{:else if routeId === "project.tool"}
					<ToolEditor toolId={nav.match.params.tool} />
				{/if}
			</div>
		</StandalonePage>
	{:else}
		<AppFrame panel={panel ? leftPanel : undefined}>
			<div class="relative flex min-w-0 flex-1">
				<div class="flex min-w-0 flex-1" inert={stacked}>
					<ChatPane mapInPane={right && mapInPane(ws)} {toggleMap} windowControls={!right} />
				</div>
				{#if stacked}
					<div class="absolute inset-0 z-30"><RightPane onclose={closeRight} /></div>
				{/if}
			</div>
			{#if right && !stacked}
				<Resizer label="Resize chat and map" onresize={(d) => panes.resize("right", panes.right - d)} onend={() => panes.save()} onreset={() => panes.reset("right")} />
				<div class="h-full shrink-0" style:width="{rightWidth}px"><RightPane onclose={closeRight} /></div>
			{/if}
		</AppFrame>
	{/if}
	{#if ws.share}<ShareDialog />{/if}
{/if}
