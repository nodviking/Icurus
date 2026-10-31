<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { notes, type Note } from "../../api/notifications.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { ago } from "../../format";

	/** AC-02.a Notifications: tabs filter by kind (the URL carries `tab`); opening an item marks it read and goes to its exact state. */
	const tab = $derived(nav.url.searchParams.get("tab") ?? "all");
	let items = $state<Note[] | null>(null);
	$effect(() => {
		const t = tab;
		items = null;
		void notes.load(t).then((x) => t === tab && (items = x ?? []));
	});
	const today = $derived((items ?? []).filter((n) => new Date(n.created_at).toDateString() === new Date().toDateString()));
	const earlier = $derived((items ?? []).filter((n) => new Date(n.created_at).toDateString() !== new Date().toDateString()));
	async function open(n: Note) {
		if (!n.read) await notes.read([n.id]);
		await nav.go(n.link);
	}
</script>

<ReadingLayout width="text">
	<div class="mb-4 flex items-center">
		<h1 class="flex-1 text-2xl font-semibold">Notifications</h1>
		<button class="text-sm text-primary hover:underline" onclick={async () => (await notes.read(), items && items.forEach((n) => (n.read = true)))}>Mark all as read</button>
	</div>
	<div class="mb-4 flex gap-4 border-b text-sm" role="tablist">
		{#each [["all", "All"], ["mentions", "Mentions"], ["runs", "Runs"], ["invitations", "Invitations"]] as [id, label] (id)}
			<a role="tab" aria-selected={tab === id} href="/notifications?tab={id}" class="-mb-px pb-2 {tab === id ? 'border-b-2 border-primary font-semibold' : 'text-muted-foreground'}">{label}</a>
		{/each}
	</div>
	{#if items === null}
		<Skeleton rows={5} height={40} />
	{:else if !items.length}
		<p class="text-muted-foreground">Nothing here yet. Mentions, finished runs and invitations show up here.</p>
	{:else}
		{#each [["Today", today], ["Earlier", earlier]] as [label, list] (label)}
			{#if (list as Note[]).length}
				<h2 class="mt-4 mb-1 font-semibold">{label}</h2>
				{#each list as Note[] as n (n.id)}
					<button class="flex w-full items-start gap-3 border-b py-2.5 text-left hover:bg-muted" onclick={() => open(n)}>
						<span class="mt-2 h-2 w-2 shrink-0 rounded-full {n.read ? '' : 'bg-primary'}" aria-label={n.read ? undefined : "Unread"}></span>
						<span class="flex-1"><span class="block">{n.text}</span><span class="text-xs text-muted-foreground">{ago(n.created_at)}</span></span>
					</button>
				{/each}
			{/if}
		{/each}
	{/if}
</ReadingLayout>
