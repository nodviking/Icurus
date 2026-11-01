<script lang="ts">
	import Button from "../../components/Button.svelte";
	import Skeleton from "../../components/Skeleton.svelte";
	import { api } from "../../api/client";
	import { current } from "../project.svelte";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";

	/** WS-10.a Tools: formula Tools in this Project, your drafts, and the built-in registry by group. */
	interface F {
		id: string;
		name: string;
		description: string;
		expression: string;
		status: string;
		scope: string;
		author: { id: string; name: string };
		benchmark_result: { status?: string; engine?: string; ran_at?: string };
	}
	interface B {
		id: string;
		name: string;
		group: string;
		summary: string;
		available: boolean;
	}
	let list = $state<{ formula: F[]; builtin: B[] } | null>(null);
	let q = $state("");
	$effect(() => {
		if (current.id) void api.get<{ formula: F[]; builtin: B[] }>(`/projects/${current.id}/tools`).then((x) => (list = x));
	});
	const match = (s: string) => s.toLowerCase().includes(q.toLowerCase());
	const shared = $derived((list?.formula ?? []).filter((f) => f.scope === "project" && match(f.name)));
	const drafts = $derived((list?.formula ?? []).filter((f) => f.scope !== "project" && f.author.id === session.user?.id && match(f.name)));
	const groups = $derived.by(() => {
		const g = new Map<string, B[]>();
		for (const t of list?.builtin ?? []) if (match(t.name)) g.set(t.group, [...(g.get(t.group) ?? []), t]);
		return [...g.entries()];
	});
	async function create() {
		const t = await api.post<{ id: string }>(`/projects/${current.id}/tools`, { name: "New formula Tool" });
		await nav.go(`/projects/${current.id}/tools/${t.id}`);
	}
</script>

<div class="flex h-full flex-col">
	<div class="shrink-0 space-y-2 px-4 pb-3">
		<Button variant="primary" size="sm" onclick={create} disabled={!current.canEdit} reason="Viewers can read and comment.">New formula Tool</Button>
		<input class="h-8 w-full rounded-md border bg-card px-2.5 text-sm" placeholder="Filter Tools …" aria-label="Filter Tools" bind:value={q} />
	</div>
	<div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4 text-sm">
		{#if !list}
			<Skeleton rows={5} height={30} />
		{:else}
			{#each [["Formula Tools in this Project", shared], ["Your drafts", drafts]] as [label, rows] (label)}
				<p class="mt-3 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{label}</p>
				{#each rows as F[] as f (f.id)}
					<a class="block border-b py-1.5 hover:bg-muted" href="/projects/{current.id}/tools/{f.id}">
						<span class="block font-medium">{f.name}</span>
						<span class="block text-xs text-muted-foreground">{f.author.id === session.user?.id ? "You" : f.author.name} · {f.status}</span>
					</a>
				{:else}
					<p class="text-xs text-muted-foreground">None.</p>
				{/each}
			{/each}
			<p class="mt-4 mb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Built-in</p>
			{#each groups as [g, tools] (g)}
				<p class="mt-2 text-xs font-medium">{g}</p>
				{#each tools as t (t.id)}
					<a class="block py-0.5 text-xs hover:text-primary {t.available ? '' : 'text-muted-foreground'}" href="/methods/tools/{t.id.toLowerCase()}">{t.id} {t.name}{t.available ? "" : " (unavailable)"}</a>
				{/each}
			{/each}
		{/if}
	</div>
</div>
