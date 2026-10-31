<script lang="ts">
	import ReadingLayout from "../ReadingLayout.svelte";
	import Button from "../../components/Button.svelte";
	import { api } from "../../api/client";
	import { session } from "../../api/session.svelte";
	import { nav } from "../../nav/nav.svelte";
	import { THEMES } from "../../themes";

	/** AU-02.c Welcome and optional onboarding. Role sets wording depth; it never limits features. */
	const roles = ["Student", "Researcher or faculty", "Analyst", "Journalist", "Other"];
	let role = $state<string | null>(null);
	let themes = $state<string[]>([]);
	let start = $state<"demo" | "empty">("demo");
	let busy = $state(false);

	async function go() {
		busy = true;
		try {
			await api.patch("/me/profile", { role, themes });
			if (start === "demo") {
				const p = await api.post<{ id: string }>("/projects/demo");
				await nav.go(nav.projectHref(p.id), { replace: true });
			} else await nav.go("/home?new=1", { replace: true });
		} finally {
			busy = false;
		}
	}
</script>

<ReadingLayout width="text">
	<h1 class="mb-1 text-2xl font-semibold">Welcome, {session.user?.name.split(" ")[0]}</h1>
	<p class="mb-8 text-sm text-muted-foreground">Two quick questions help ICURUS pick good defaults. You can skip them.</p>

	<fieldset class="mb-6">
		<legend class="mb-2 font-medium">What best describes you?</legend>
		<div class="flex flex-wrap gap-2">
			{#each roles as r (r)}
				<button type="button" class="rounded-full border px-3 py-1 text-sm {role === r ? 'border-primary bg-brand-soft' : ''}" aria-pressed={role === r} onclick={() => (role = r)}>{r}</button>
			{/each}
		</div>
	</fieldset>
	<fieldset class="mb-6">
		<legend class="mb-2 font-medium">What do you work on?</legend>
		<div class="flex flex-wrap gap-2">
			{#each THEMES as t (t.id)}
				{@const on = themes.includes(t.id)}
				<button type="button" class="rounded-full border px-3 py-1 text-sm {on ? 'border-primary bg-brand-soft' : ''}" aria-pressed={on} onclick={() => (themes = on ? themes.filter((x) => x !== t.id) : [...themes, t.id])}>{t.title}</button>
			{/each}
		</div>
	</fieldset>
	<fieldset class="mb-8">
		<legend class="mb-2 font-medium">How would you like to start?</legend>
		<div class="grid gap-3 sm:grid-cols-2">
			<button type="button" class="rounded-lg border p-4 text-left {start === 'demo' ? 'border-primary ring-2 ring-primary/20' : ''}" aria-pressed={start === "demo"} onclick={() => (start = "demo")}>
				<span class="block font-medium">Open the demo Project</span><span class="text-sm text-muted-foreground">A copy of a finished study you can explore and re-run. Marked as demo.</span>
			</button>
			<button type="button" class="rounded-lg border p-4 text-left {start === 'empty' ? 'border-primary ring-2 ring-primary/20' : ''}" aria-pressed={start === "empty"} onclick={() => (start = "empty")}>
				<span class="block font-medium">Start an empty Project</span><span class="text-sm text-muted-foreground">Name it and ask your first question.</span>
			</button>
		</div>
	</fieldset>
	<div class="flex items-center gap-4">
		<Button variant="primary" onclick={go} disabled={busy}>Continue</Button>
		<a href="/home" class="text-sm text-primary hover:underline">Skip for now</a>
	</div>
</ReadingLayout>
