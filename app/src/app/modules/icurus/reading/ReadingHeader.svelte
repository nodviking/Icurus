<script lang="ts">
	import Logo from "../components/Logo.svelte";
	import Avatar from "../components/Avatar.svelte";
	import Button from "../components/Button.svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import Bell from "../components/Bell.svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import { session } from "../api/session.svelte";
	import { nav } from "../nav/nav.svelte";

	/** The reading-grammar header (ICU-IA-001 §8.1): 60 px, logo to Home or Landing, search when signed in. */
	const user = $derived(session.user);
	let menu = $state(false);
</script>

<header class="flex h-[60px] shrink-0 items-center gap-4 border-b bg-titlebar pr-4 text-titlebar-foreground" style:padding-left="max(16px, var(--fw-titlebar-inset, 0px))" data-tauri-drag-region>
	<a href={user ? "/home" : "/"} class="shrink-0" aria-label="ICURUS home"><Logo label /></a>
	{#if user}
		<div class="flex flex-1 justify-center" data-tauri-drag-region>
			<button class="flex h-8 w-full max-w-md items-center gap-2 rounded-md border bg-card px-3 text-sm text-muted-foreground" onclick={() => nav.go("/home?q=")}>
				<Icon name="search" size={14} /><span class="flex-1 text-left">Search projects, Results, Papers …</span><kbd class="rounded border px-1 text-[10px]">Ctrl K</kbd>
			</button>
		</div>
		<Bell />
		<div class="relative">
			<button class="rounded-full" aria-haspopup="menu" aria-expanded={menu} aria-label="Account menu" onclick={() => (menu = !menu)}><Avatar {user} size={26} /></button>
			{#if menu}
				<div class="absolute right-0 top-9 z-20 w-56 rounded-md border bg-popover p-1 text-sm shadow-md" role="menu">
					<div class="px-2 py-1.5 text-xs text-muted-foreground">{user.email}</div>
					<a role="menuitem" class="block rounded px-2 py-1.5 hover:bg-muted" href="/settings/profile" onclick={() => (menu = false)}>Settings</a>
					<button role="menuitem" class="block w-full rounded px-2 py-1.5 text-left hover:bg-muted" onclick={async () => ((menu = false), await session.signOut(), nav.go("/"))}>Sign out</button>
				</div>
			{/if}
		</div>
	{:else}
		<nav class="flex flex-1 items-center gap-4 text-sm" data-tauri-drag-region>
			<a href="/methods" class="hover:underline">Methods</a>
			<a href="/status" class="hover:underline">Status</a>
		</nav>
		<Button variant="quiet" href="/login">Sign in</Button>
		<Button variant="primary" href="/signup">Create account</Button>
	{/if}
	<WindowControls />
</header>
