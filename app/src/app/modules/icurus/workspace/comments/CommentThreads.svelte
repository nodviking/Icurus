<script lang="ts">
	import Avatar from "../../components/Avatar.svelte";
	import { comments, type CommentT } from "./comments.svelte";
	import { current } from "../project.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ago } from "../../format";

	/**
	 * WS-12.a Comments on an anchor: threads with replies, @mentions and Resolve. Reply with Enter
	 * (T16). Comments are anchored to a Result version and stay with it.
	 */
	let { anchor, note = "" }: { anchor: string; note?: string } = $props();
	let draft = $state("");
	let replies = $state<Record<string, string>>({});
	let filter = $state<"open" | "resolved" | "all">("open");
	$effect(() => {
		if (current.id) comments.open(current.id);
	});
	const threads = $derived(comments.threads(anchor).filter((t) => (filter === "all" ? true : filter === "open" ? !t.root.resolved : t.root.resolved)));
	const counts = $derived({ open: comments.threads(anchor).filter((t) => !t.root.resolved).length, resolved: comments.threads(anchor).filter((t) => t.root.resolved).length });
	async function post(e: KeyboardEvent | SubmitEvent, parent?: CommentT) {
		if (e instanceof KeyboardEvent && (e.key !== "Enter" || e.shiftKey)) return;
		e.preventDefault();
		const text = parent ? replies[parent.id]?.trim() : draft.trim();
		if (!text) return;
		const c = await comments.add(parent ? { text, parent_id: parent.id } : { text, anchor });
		if (parent) replies[parent.id] = "";
		else {
			draft = "";
			void nav.set({ comment: c.id });
		}
	}
</script>

<div class="space-y-3 text-sm">
	<div class="flex gap-2 text-xs">
		{#each [["open", `${counts.open} open`], ["resolved", `${counts.resolved} resolved`], ["all", "All"]] as [id, label] (id)}
			<button class="rounded-full border px-2 py-0.5 {filter === id ? 'border-primary bg-brand-soft' : ''}" aria-pressed={filter === id} onclick={() => (filter = id as typeof filter)}>{label}</button>
		{/each}
	</div>
	{#each threads as t (t.root.id)}
		<div class="rounded-md border p-2 {nav.ws.comment === t.root.id ? 'ring-2 ring-primary/40' : ''}">
			{#each [t.root, ...t.replies] as c (c.id)}
				<div class="mb-1.5 flex gap-2">
					<Avatar user={c.author} size={20} />
					<div class="min-w-0 flex-1">
						<p class="text-xs"><span class="font-medium">{c.author.name}</span> <span class="text-muted-foreground">{ago(c.created_at)}</span></p>
						<p class={c.deleted ? "text-muted-foreground italic" : ""}>{c.deleted ? "Deleted" : c.text}</p>
					</div>
				</div>
			{/each}
			<div class="mt-1 flex items-center gap-2">
				<input class="h-7 min-w-0 flex-1 rounded border bg-card px-2 text-xs" placeholder="Reply …" aria-label="Reply" bind:value={replies[t.root.id]} onkeydown={(e) => post(e, t.root)} />
				<button class="text-xs text-primary hover:underline" onclick={() => comments.resolve(t.root, !t.root.resolved)}>{t.root.resolved ? "Reopen" : "Resolve"}</button>
			</div>
		</div>
	{:else}
		<p class="text-muted-foreground">{filter === "open" ? "No open Comments." : "Nothing here."}</p>
	{/each}
	<form onsubmit={(e) => post(e)}>
		<textarea class="w-full resize-none rounded-md border bg-card p-2 text-sm" rows="2" placeholder="Comment, or @name to mention …" aria-label="New Comment" bind:value={draft} onkeydown={(e) => post(e)}></textarea>
		{#if note}<p class="text-xs text-muted-foreground">{note}</p>{/if}
	</form>
</div>
