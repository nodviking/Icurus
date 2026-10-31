<script lang="ts">
	import { tick } from "svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import Avatar from "../components/Avatar.svelte";
	import Button from "../components/Button.svelte";
	import Dialog from "../components/Dialog.svelte";
	import Banner from "../components/Banner.svelte";
	import ChatSkeleton from "./thread/ChatSkeleton.svelte";
	import Logo from "../components/Logo.svelte";
	import UnderstandingCard from "./thread/UnderstandingCard.svelte";
	import ClarifyCard from "./thread/ClarifyCard.svelte";
	import PlanCard from "./thread/PlanCard.svelte";
	import AnswerCard from "./thread/AnswerCard.svelte";
	import ResearchAnswer from "./thread/ResearchAnswer.svelte";
	import ResearchPlan from "./thread/ResearchPlan.svelte";
	import ScopeCard from "./thread/ScopeCard.svelte";
	import ErrorCard from "./thread/ErrorCard.svelte";
	import JobsPopover from "./JobsPopover.svelte";
	import { threads } from "./threads.svelte";
	import { current } from "./project.svelte";
	import { data } from "./data.svelte";
	import { jobs } from "./jobs.svelte";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";
	import { ui } from "../ui.svelte";
	import { DEPTHS, DOMAINS } from "../themes";
	import { methodsData } from "../reading/pages/methods";
	import type { MessageT } from "../api/types";

	/**
	 * WS-02 the chat: one Thread with its messages and the composer, or a quiet start page for a
	 * conversation with nothing in it yet. The map lives in the right pane only: it opens by itself
	 * when an answer has something geographic to show.
	 */
	let { mapInPane, toggleMap, windowControls }: { mapInPane: boolean; toggleMap: () => void; windowControls: boolean } = $props();
	let composer = $state("");
	let input = $state<HTMLTextAreaElement>();
	let scroller = $state<HTMLDivElement>();
	let menu = $state(false);
	let addMenu = $state(false);
	let confirmShare = $state(false);
	let notify = $state(true);
	let sendError = $state<string | null>(null);
	$effect(() => {
		void composer;
		sendError = null;
	});
	let model = $state<string | null>(null);
	$effect(() => void methodsData().then((m) => (model = m.model.name), () => {}));
	const p = $derived(current.project);
	const viewer = $derived(current.role === "viewer");
	const threadId = $derived(nav.ws.thread?.split(".")[0] ?? null);
	const open = $derived(threads.open && threads.open.id === threadId ? threads.open : null);
	const online = $derived(Object.values(data.presence).filter((m) => m.id !== session.user?.id));
	const personal = $derived(!!p?.personal);
	const empty = $derived(!threadId || (!!open && !open.messages.length));

	let requested: string | null = null;
	$effect(() => {
		const id = threadId;
		if (!threads.ready) return;
		if (!id) {
			threads.open = null;
			requested = null;
		} else if (threads.open?.id === id) requested = id;
		else if (requested !== id) {
			requested = id;
			void threads.load(id);
		}
	});
	const retryLoad = () => {
		threads.error = null;
		if (threadId) void threads.load(threadId);
	};
	// keep the newest message in view, or scroll to the message named in the URL
	$effect(() => {
		void open?.messages.length;
		const anchor = nav.ws.thread?.includes(".") ? nav.ws.thread : null;
		void tick().then(() => {
			const el = anchor ? scroller?.querySelector(`[data-msg="${anchor}"]`) : null;
			if (el && open?.messages.at(-1)?.id === anchor) el.scrollIntoView({ block: "end" });
			else if (scroller) scroller.scrollTop = scroller.scrollHeight;
		});
	});
	// DQ-3: when an answer arrives, its Result is selected automatically (and the right pane opens on it)
	let answered = new Set<string>();
	$effect(() => {
		const last = open?.messages.at(-1);
		// a research answer does this itself, once it has seen its own run end
		if (last?.kind === "answer" && last.data.result_id && !last.data.answer_id && !answered.has(last.id)) {
			answered.add(last.id);
			if (Date.now() - new Date(last.created_at).getTime() < 15000) void nav.set({ sel: { kind: "result", id: last.data.result_id } });
		}
	});
	// a question carried through sign-up or "Try an example" waits in the composer; the user presses Enter
	$effect(() => {
		const q = nav.url.searchParams.get("ask");
		if (q) {
			ui.composerText = q;
			const u = new URL(nav.url);
			u.searchParams.delete("ask");
			void nav.go(u.pathname + u.search, { replace: true });
		}
	});
	$effect(() => {
		if (ui.composerText != null) {
			composer = ui.composerText;
			ui.composerText = null;
			void tick().then(() => input?.focus());
		}
	});
	$effect(() => {
		if (ui.askFocus) input?.focus();
	});
	// the textarea grows with its text, up to a limit
	$effect(() => {
		void composer;
		if (!input) return;
		input.style.height = "auto";
		input.style.height = `${Math.min(220, input.scrollHeight)}px`;
	});

	let sendCooldown = false;
	async function send(e?: Event) {
		e?.preventDefault();
		if (sendCooldown) return;
		const text = composer.trim();
		if (!text || threads.sending) return;
		sendCooldown = true;
		const chip = ui.askRegion;
		const target = ui.askTarget;
		composer = "";
		ui.askRegion = null;
		ui.askTarget = null;
		try {
			await threads.ask(text, chip?.id, ui.mode, target ? [{ frame: target.frame, text: target.text }] : []);
		} catch (err) {
			// nothing was sent: the question goes back in the box, with the reason beside it
			composer = text;
			ui.askRegion = chip;
			ui.askTarget = target;
			sendError = err instanceof Error ? err.message : String(err);
		} finally {
			setTimeout(() => {
				sendCooldown = false;
			}, 300);
		}
	}
	function key(e: KeyboardEvent) {
		if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
			e.preventDefault();
			send(e);
		}
	}
	function fill(q: string) {
		composer = q;
		input?.focus();
	}
	const TARGET_ICON: Record<string, string> = { sky_icrs: "sparkles", heliographic: "sun", selenographic: "moon", station: "radio-tower" };
	const people = $derived(open?.people ?? {});
	const memberName = (id: string | null) => (id && (people[id]?.name ?? current.project?.members.find((m) => m.id === id)?.name)) || "Someone";
	const hidden = (m: MessageT) => m.kind === "understanding" && !!m.data.done && !m.data.slots?.length;
	const shown = $derived((open?.messages ?? []).filter((m) => !hidden(m)));
	const lastAnswer = $derived(shown.findLast((m) => m.kind === "answer" && m.data.answer_id)?.id ?? null);
	const lastPlan = $derived(open?.messages.findLastIndex((x) => x.kind === "plan") ?? -1);
	const placeholder = $derived(viewer && open?.visibility !== "shared" ? "Viewers can read and comment" : open?.visibility === "shared" ? "Message, or @ICURUS to ask …" : open ? "Ask a follow-up …" : "Ask about a place, the Sun, a planet, a galaxy, the sea or the climate …");
</script>

{#snippet composerBox()}
	<form class="@container relative mx-auto w-full max-w-[780px] min-w-0" onsubmit={send}>
		{#if sendError}<p class="mb-2 text-[13px] text-destructive" role="alert">Not sent: {sendError}</p>{/if}
		<div class="rounded-2xl border bg-raised px-3 pt-3 pb-2.5 shadow-sm transition-colors focus-within:border-primary/40">
			{#if ui.askTarget}
				<div class="mb-2 flex items-center gap-1 px-1"><span class="flex items-center gap-1 rounded-md bg-brand-soft px-2 py-0.5 text-xs text-primary"><Icon name={TARGET_ICON[ui.askTarget.frame] ?? "crosshair"} size={12} />{ui.askTarget.name}</span><button type="button" class="rounded p-0.5 text-muted-foreground hover:text-foreground" aria-label="Remove target" onclick={() => (ui.askTarget = null)}><Icon name="x" size={12} /></button></div>
			{/if}
			{#if ui.askRegion}
				<div class="mb-2 flex items-center gap-1 px-1"><span class="flex items-center gap-1 rounded-md bg-brand-soft px-2 py-0.5 text-xs text-primary"><Icon name="pentagon" size={12} />{ui.askRegion.name}</span><button type="button" class="rounded p-0.5 text-muted-foreground hover:text-foreground" aria-label="Remove Region" onclick={() => (ui.askRegion = null)}><Icon name="x" size={12} /></button></div>
			{/if}
			<textarea
				bind:this={input}
				bind:value={composer}
				rows="1"
				class="block max-h-[220px] min-h-[28px] w-full min-w-0 resize-none overflow-y-auto bg-transparent px-1.5 text-[15px] leading-relaxed outline-none placeholder:text-muted-foreground"
				{placeholder}
				aria-label="Ask a question"
				disabled={viewer && open?.visibility !== "shared"}
				onkeydown={key}></textarea>
			<div class="mt-3 flex flex-wrap items-center gap-x-1.5 gap-y-2">
				<div class="relative shrink-0">
					<button type="button" class="flex h-8 w-8 items-center justify-center rounded-full border text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Add" aria-haspopup="menu" aria-expanded={addMenu} title="Add a Region or data to this question" onclick={() => (addMenu = !addMenu)}><Icon name="plus" size={17} /></button>
					{#if addMenu}
						<div class="absolute bottom-11 left-0 z-40 w-60 rounded-lg border bg-popover p-1 text-sm shadow-lg" role="menu">
							<button type="button" role="menuitem" class="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-muted disabled:opacity-50" disabled={!current.canEdit} onclick={() => ((addMenu = false), (ui.tool = "draw"), nav.set({ left: "regions", map: true }))}><Icon name="pencil-ruler" size={15} class="text-muted-foreground" />Draw a Region</button>
							<button type="button" role="menuitem" class="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-muted" onclick={() => ((addMenu = false), nav.set({ left: "regions" }))}><Icon name="pentagon" size={15} class="text-muted-foreground" />Use a saved Region</button>
							<button type="button" role="menuitem" class="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-muted" onclick={() => ((addMenu = false), nav.set({ left: "data" }))}><Icon name="upload" size={15} class="text-muted-foreground" />Upload data</button>
							<button type="button" role="menuitem" class="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-muted" onclick={() => ((addMenu = false), nav.set({ left: "catalogue" }))}><Icon name="satellite" size={15} class="text-muted-foreground" />Browse the catalogue</button>
						</div>
					{/if}
				</div>
				<button type="button" class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border {mapInPane ? 'border-primary/50 bg-brand-soft text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground'}" aria-label={mapInPane ? "Hide map" : "Show map"} aria-pressed={mapInPane} title="{mapInPane ? 'Hide' : 'Show'} map (M)" onclick={toggleMap}><Icon name="globe" size={17} /></button>
				<button type="button" class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border {nav.ws.drawer === 'pipeline' ? 'border-primary/50 bg-brand-soft text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground'}" aria-label="Pipeline" aria-pressed={nav.ws.drawer === "pipeline"} title="Show how the selected Result was computed (P)" onclick={() => nav.set({ drawer: nav.ws.drawer === "pipeline" ? null : "pipeline" })}><Icon name="sliders-horizontal" size={16} /></button>
				<div class="flex h-8 shrink-0 items-center rounded-full border p-0.5 text-[13px]" role="radiogroup" aria-label="Research depth">
					{#each DEPTHS as md (md.id)}
						<button type="button" role="radio" aria-checked={ui.mode === md.id} title={md.help} class="h-full rounded-full px-2.5 whitespace-nowrap {ui.mode === md.id ? 'bg-brand-soft text-primary' : 'text-muted-foreground hover:text-foreground'}" onclick={() => (ui.mode = md.id)}>{md.label}</button>
					{/each}
				</div>
				<span class="min-w-0 flex-1"></span>
				{#if model}<span class="hidden h-8 max-w-[220px] min-w-0 items-center gap-1.5 rounded-lg border px-2.5 text-[13px] text-muted-foreground @2xl:flex" title="The language model writes plans and answers; it never produces a measurement."><Logo size={13} /><span class="truncate">{model}</span></span>{/if}
				<button type="submit" title={threads.sending ? "Sending" : "Send (Enter)"} class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground transition-opacity hover:bg-primary/90 disabled:opacity-35" aria-label="Send" disabled={!composer.trim() || threads.sending}>
					{#if threads.sending}<span class="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent"></span>{:else}<Icon name="arrow-up" size={18} />{/if}
				</button>
			</div>
		</div>
	</form>
{/snippet}

<section class="@container/chat flex h-full min-w-0 flex-1 flex-col rounded-2xl border bg-background" aria-label="Chat">
	<header class="relative flex h-14 shrink-0 items-center gap-2 border-b px-4" data-tauri-drag-region>
		<Icon name={personal ? "message-square" : "folder"} size={18} class="shrink-0 text-muted-foreground" />
		{#if p}
			<span class="max-w-[40%] min-w-0 shrink-[2] truncate text-[15px] font-medium" title={personal ? "Not part of any Project" : p.name}>{personal ? "Independent chat" : p.name}</span>
			{#if p.demo}<span class="rounded border px-1.5 text-[10px] text-muted-foreground">Demo</span>{/if}
		{:else}
			<span class="h-3 w-40 animate-pulse rounded bg-muted"></span>
		{/if}
		{#if open}
			<Icon name="chevron-right" size={14} class="shrink-0 text-muted-foreground" />
			<div class="relative min-w-0 flex-1">
				<button class="flex max-w-full min-w-0 items-center gap-1 rounded-md px-1.5 py-1 text-[15px] text-muted-foreground hover:bg-muted hover:text-foreground" title={open.title} aria-label="Chat menu" aria-haspopup="menu" aria-expanded={menu} onclick={() => (menu = !menu)}>
					<span class="truncate">{open.title}</span><Icon name="chevron-down" size={14} />
				</button>
				{#if menu}
					<div class="absolute top-9 left-0 z-40 w-56 rounded-lg border bg-popover p-1 text-sm shadow-lg" role="menu">
						<p class="px-2.5 py-1.5 text-xs text-muted-foreground">{personal ? "Only you can see this chat" : open.visibility === "shared" ? "Shared with the Project" : "Private to you"}</p>
						{#if open.owner_id === session.user?.id && !personal}
							<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-muted" onclick={() => ((menu = false), open.visibility === "shared" ? threads.share(true) : (confirmShare = true))}>{open.visibility === "shared" ? "Make private" : "Share with Project"}</button>
						{/if}
					</div>
				{/if}
			</div>
		{/if}
		{#if !open}<span class="min-w-0 flex-1" data-tauri-drag-region></span>{/if}
		<button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2 text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Jobs" title="Land runs in this workspace: progress and logs" onclick={() => (jobs.popover = !jobs.popover)}>
			{#if jobs.active.length}<span class="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent"></span>{jobs.active.length}<span class="hidden @lg/chat:inline">running</span>{:else}<Icon name="activity" size={15} /><span class="hidden @lg/chat:inline">Jobs</span>{/if}
		</button>
		{#if jobs.popover}<JobsPopover />{/if}
		{#if online.length}
			<div class="flex shrink-0 -space-x-1.5" aria-label="Members online">
				{#each online.slice(0, 3) as m (m.id)}<Avatar user={m} size={24} ring />{/each}
				{#if online.length > 3}<span class="flex h-6 items-center rounded-full bg-muted px-1.5 text-[10px]">+{online.length - 3}</span>{/if}
			</div>
		{/if}
		{#if viewer}
			<span class="shrink-0 rounded border px-1.5 text-[11px] text-muted-foreground">Viewer</span>
		{:else if !personal}
			<button class="h-8 shrink-0 rounded-md bg-muted px-3 text-[13px] font-medium hover:bg-accent" title="Invite people to this Project, or make a read-only Snapshot" onclick={() => nav.set({ share: "people" })}>Share</button>
		{/if}
		{#if windowControls}<WindowControls />{/if}
	</header>

	{#if empty && (!threadId || open)}
		<div class="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-6 pb-10">
			<div class="mb-7 flex flex-col items-center text-center">
				<span class="mb-4 text-foreground/90"><Logo size={40} /></span>
				<h1 class="text-[26px] font-semibold tracking-tight">What would you like to find out?</h1>
				<p class="mt-1.5 max-w-[620px] text-muted-foreground">Ask about the land, the solid Earth, the Sun, planets, the sky, oceans, weather or climate. ICURUS picks the data and methods and shows how sure it is.{personal ? " This chat is not part of any Project." : ""}</p>
			</div>
			{@render composerBox()}
			<div class="mt-5 flex max-w-[780px] flex-wrap justify-center gap-2">
				{#each DOMAINS as d (d.id)}
					<button class="flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground" title="Example: {d.example}" onclick={() => fill(d.example)}><Icon name={d.icon} size={14} />{d.title}</button>
				{/each}
			</div>
		</div>
	{:else if !open}
		<div class="min-h-0 flex-1 overflow-y-auto">
			{#if threads.error}
				<div class="mx-auto w-full max-w-[780px] px-6 py-8">
					<Banner kind="error">
						This conversation could not load. {threads.error}
						{#snippet actions()}<Button size="sm" onclick={retryLoad}>Try again</Button><Button size="sm" onclick={() => threads.newThread()}>New chat</Button>{/snippet}
					</Banner>
				</div>
			{:else}
				<ChatSkeleton />
			{/if}
		</div>
	{:else}
		<div bind:this={scroller} class="min-h-0 flex-1 overflow-y-auto">
			<div class="mx-auto w-full max-w-[780px] min-w-0 space-y-5 px-6 py-8">
				{#each shown as m, i (m.id)}
					{@const first = m.role === "assistant" && shown[i - 1]?.role !== "assistant"}
					<div data-msg={m.id} class="min-w-0 {nav.ws.thread === m.id ? 'rounded-xl ring-2 ring-primary/30 ring-offset-4 ring-offset-background' : ''}">
						{#if m.role === "user"}
							<div class="flex flex-col items-end">
								{#if open.visibility === "shared"}<p class="mb-1 text-xs text-muted-foreground">{memberName(m.author_id)}</p>{/if}
								<div class="max-w-[85%] rounded-2xl bg-raised px-4 py-2.5 text-[15px] leading-relaxed break-words whitespace-pre-wrap">
									{#if m.data.region}<span class="mr-1.5 inline-flex items-center gap-1 rounded-md bg-brand-soft px-1.5 text-xs text-primary"><Icon name="pentagon" size={11} />{m.data.region.name}</span>{/if}{m.text}
								</div>
							</div>
						{:else}
							{#if first}
								<div class="mb-2 flex items-center gap-2.5"><span class="text-foreground"><Logo size={20} /></span><span class="font-medium">ICURUS</span>{#if open.status}<span class="min-w-0 truncate text-[13px] text-muted-foreground">{open.status}</span>{/if}</div>
							{/if}
							<div class="min-w-0 pl-[30px] text-[15px]">
								{#if m.kind === "understanding"}<UnderstandingCard message={m} />
								{:else if m.kind === "clarify"}<ClarifyCard message={m} />
								{:else if m.kind === "plan" && m.data.answer_id}<ResearchPlan message={m} latest={open.messages.indexOf(m) === lastPlan} />
								{:else if m.kind === "answer" && m.data.answer_id}<ResearchAnswer message={m} latest={m.id === lastAnswer} />
								{:else if m.kind === "plan"}<PlanCard message={m} latest={open.messages.indexOf(m) === lastPlan} />
								{:else if m.kind === "answer"}<AnswerCard message={m} />
								{:else if m.kind === "scope"}<ScopeCard message={m} />
								{:else if m.kind === "error"}<ErrorCard message={m} />
								{:else}<p class="leading-relaxed">{m.text}</p>{/if}
							</div>
						{/if}
					</div>
				{/each}
			</div>
		</div>
		<div class="shrink-0 px-6 pt-1 pb-5">{@render composerBox()}</div>
	{/if}
</section>

<svelte:window onpointerdown={(e) => {
	const t = e.target as HTMLElement;
	if (menu && !t.closest("[role=menu],[aria-label='Chat menu']")) menu = false;
	if (addMenu && !t.closest("[role=menu],[aria-label='Add']")) addMenu = false;
}} />

<Dialog open={confirmShare} title="Share this chat with the Project?" onclose={() => (confirmShare = false)}>
	<p class="text-sm">All {current.project?.members.length ?? ""} members will see every message, including earlier ones, and can reply. Results from this chat are already visible to members.</p>
	<label class="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" bind:checked={notify} />Notify members</label>
	{#snippet actions()}
		<Button onclick={() => (confirmShare = false)}>Cancel</Button>
		<Button variant="primary" onclick={async () => ((confirmShare = false), await threads.share(true, notify))}>Share with Project</Button>
	{/snippet}
</Dialog>
