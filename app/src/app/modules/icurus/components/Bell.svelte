<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { notes } from "../api/notifications.svelte";
	import { nav } from "../nav/nav.svelte";
	import { ago } from "../format";

	/** AC-02.b The bell: the latest five, "See all", and an empty state that names what will appear. */
	let { up = false }: { up?: boolean } = $props();
	let open = $state(false);
	let el = $state<HTMLDivElement>();
	$effect(() => notes.start());
	$effect(() => {
		if (!open) return;
		const away = (e: PointerEvent) => !el?.contains(e.target as Node) && (open = false);
		setTimeout(() => window.addEventListener("pointerdown", away), 0);
		return () => window.removeEventListener("pointerdown", away);
	});
	async function go(n: (typeof notes.items)[number]) {
		open = false;
		if (!n.read) await notes.read([n.id]);
		await nav.go(n.link);
	}
</script>

<div class="relative" bind:this={el}>
	<button class="relative rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Notifications{notes.unread ? `, ${notes.unread} unread` : ''}" aria-expanded={open} onclick={() => (open = !open)}>
		<Icon name="bell" size={16} />
		{#if notes.unread}<span class="absolute top-0.5 right-0.5 h-2 w-2 rounded-full bg-primary"></span>{/if}
	</button>
	{#if open}
		<div class="absolute z-40 w-80 rounded-lg border bg-popover p-2 text-sm shadow-lg {up ? 'bottom-9 left-0' : 'top-9 right-0'}" role="dialog" aria-label="Notifications">
			<p class="px-1 pb-1 font-semibold">Notifications</p>
			{#each notes.items.slice(0, 5) as n (n.id)}
				<button class="flex w-full items-start gap-2 rounded px-1 py-1.5 text-left hover:bg-muted" onclick={() => go(n)}>
					<span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full {n.read ? '' : 'bg-primary'}"></span>
					<span class="min-w-0 flex-1"><span class="block">{n.text}</span><span class="text-xs text-muted-foreground">{ago(n.created_at)}</span></span>
				</button>
			{:else}
				<p class="px-1 py-2 text-muted-foreground">Nothing new. Mentions, finished runs and invitations show up here.</p>
			{/each}
			<div class="mt-1 flex justify-between border-t px-1 pt-2 text-xs">
				<a class="text-primary hover:underline" href="/notifications?tab=all" onclick={() => (open = false)}>See all</a>
				<a class="text-primary hover:underline" href="/settings/notifications" onclick={() => (open = false)}>Notification settings</a>
			</div>
		</div>
	{/if}
</div>
