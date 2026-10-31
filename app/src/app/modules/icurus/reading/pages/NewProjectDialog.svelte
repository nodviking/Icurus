<script lang="ts">
	import Dialog from "../../components/Dialog.svelte";
	import Field from "../../components/Field.svelte";
	import Button from "../../components/Button.svelte";
	import Icon from "$fanwit/icons/Icon.svelte";
	import ThemeOptions from "../../components/ThemeOptions.svelte";
	import { api, ApiError } from "../../api/client";
	import { nav } from "../../nav/nav.svelte";
	import { session } from "../../api/session.svelte";
	import { projects } from "../../shell/projects.svelte";
	import type { Project } from "../../api/types";

	/**
	 * AC-01.c/d New Project. Only the name is required (1 to 80 characters); Enter submits (T1: three
	 * interactions). Contributors get an invitation by email; anyone already working with you is
	 * offered as you type.
	 */
	let { open, onclose }: { open: boolean; onclose: () => void } = $props();
	const NAME_MAX = 80;
	const DESC_MAX = 2000;
	const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
	const REF = /^[A-Za-z0-9][A-Za-z0-9._/-]*$/;

	let name = $state("");
	let description = $state("");
	let theme = $state("");
	let subdomain = $state("");
	let ref = $state("");
	let contributor = $state("");
	let contributors = $state<string[]>([]);
	let colleagues = $state<{ id: string; name: string; email: string }[]>([]);
	let errors = $state<{ name?: string; ref?: string; contributor?: string; form?: string }>({});
	let busy = $state(false);

	$effect(() => {
		if (open) void api.get<typeof colleagues>("/me/colleagues").then((c) => (colleagues = c), () => (colleagues = []));
	});
	const matches = $derived.by(() => {
		const q = contributor.trim().toLowerCase();
		if (!q) return [];
		return colleagues.filter((c) => !contributors.includes(c.email) && (c.email.toLowerCase().includes(q) || c.name.toLowerCase().includes(q))).slice(0, 5);
	});
	const known = (email: string) => colleagues.find((c) => c.email === email)?.name ?? null;

	function addContributor(raw = contributor) {
		const email = raw.trim().toLowerCase().replace(/,$/, "");
		if (!email) return;
		if (!EMAIL.test(email)) return void (errors = { ...errors, contributor: "That is not an email address." });
		if (email === session.user?.email.toLowerCase()) return void (errors = { ...errors, contributor: "You will be the Owner already." });
		if (!contributors.includes(email)) contributors = [...contributors, email];
		contributor = "";
		errors = { ...errors, contributor: undefined };
	}
	function contributorKey(e: KeyboardEvent) {
		if (e.key === "Enter" || e.key === ",") {
			e.preventDefault();
			addContributor();
		} else if (e.key === "Backspace" && !contributor && contributors.length) contributors = contributors.slice(0, -1);
	}
	function validate() {
		const next: typeof errors = {};
		const n = name.trim();
		if (!n) next.name = "Give your Project a name.";
		else if (n.length > NAME_MAX) next.name = `Use at most ${NAME_MAX} characters.`;
		if (ref.trim() && !REF.test(ref.trim())) next.ref = "Use letters, numbers and . _ / - only, starting with a letter or number.";
		errors = next;
		if (next.name) document.getElementById("np-name")?.focus();
		else if (next.ref) document.getElementById("np-ref")?.focus();
		return !next.name && !next.ref;
	}
	async function create(e?: SubmitEvent) {
		e?.preventDefault();
		addContributor();
		if (errors.contributor || !validate()) return;
		busy = true;
		try {
			const p = await api.post<Project>("/projects", {
				name: name.trim(),
				description: description.trim(),
				theme: theme || null,
				subdomain: subdomain.trim() || null,
				ref: ref.trim() || null,
				contributors: contributors.map((email) => ({ email }))
			});
			name = description = theme = subdomain = ref = contributor = "";
			contributors = [];
			void projects.load();
			await nav.go(nav.projectHref(p.id), { replace: true });
		} catch (err) {
			if (err instanceof ApiError && err.code === "ref_taken") errors = { ref: err.message };
			else errors = { form: err instanceof Error ? err.message : String(err) };
		} finally {
			busy = false;
		}
	}
	const input = "w-full rounded-md border border-input bg-card px-3 text-sm outline-none focus:border-ring focus:ring-2 focus:ring-ring/30";
	const label = "text-xs font-medium text-muted-foreground";
</script>

<Dialog {open} title="New Project" {onclose} width={540}>
	<form id="np-form" class="flex flex-col gap-3.5" onsubmit={create} novalidate>
		<Field id="np-name" label="Name (required)" bind:value={name} error={errors.name} autofocus maxlength={NAME_MAX} placeholder="For example: Joshimath slope study" required aria-required="true" />
		<div class="flex flex-col gap-1">
			<div class="flex items-baseline justify-between"><label for="np-desc" class={label}>Description</label><span class="text-[11px] text-muted-foreground tabular-nums">{description.length} / {DESC_MAX}</span></div>
			<textarea id="np-desc" rows="3" maxlength={DESC_MAX} class="{input} resize-y py-2" placeholder="What this Project studies and why" bind:value={description}></textarea>
		</div>
		<div class="grid gap-3.5 sm:grid-cols-2">
			<div class="flex flex-col gap-1">
				<label for="np-theme" class={label}>Theme</label>
				<select id="np-theme" class="{input} h-9" bind:value={theme}><option value="">Not set</option><ThemeOptions /></select>
			</div>
			<Field id="np-sub" label="Subdomain" bind:value={subdomain} maxlength={80} placeholder="For example: glacial lakes" />
		</div>
		<Field id="np-ref" label="Reference" bind:value={ref} error={errors.ref} maxlength={40} placeholder="For example: GLOF-2026/01" hint="Your own identifier, such as a grant or study number. Unique among your Projects." />
		<div class="relative flex flex-col gap-1">
			<label for="np-people" class={label}>Contributors</label>
			<div class="flex min-h-9 flex-wrap items-center gap-1.5 rounded-md border bg-card px-2 py-1 focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/30 {errors.contributor ? 'border-destructive' : 'border-input'}">
				{#each contributors as email (email)}
					<span class="flex max-w-full min-w-0 items-center gap-1 rounded bg-muted px-1.5 py-0.5 text-xs" title={known(email) ? `${known(email)}, ${email}` : `${email} will get an invitation by email`}>
						<span class="truncate">{known(email) ?? email}</span>
						<button type="button" class="shrink-0 rounded text-muted-foreground hover:text-foreground" aria-label="Remove {email}" onclick={() => (contributors = contributors.filter((x) => x !== email))}><Icon name="x" size={12} /></button>
					</span>
				{/each}
				<input id="np-people" class="h-7 min-w-[160px] flex-1 bg-transparent text-sm outline-none" placeholder={contributors.length ? "Add another" : "Email addresses, separated by commas"} autocomplete="off" aria-invalid={!!errors.contributor} aria-describedby="np-people-msg" bind:value={contributor} onkeydown={contributorKey} onblur={() => setTimeout(() => addContributor(), 150)} />
			</div>
			{#if matches.length}
				<ul class="absolute top-full z-10 mt-1 w-full rounded-md border bg-popover p-1 text-sm shadow-lg">
					{#each matches as c (c.id)}
						<li><button type="button" class="flex w-full min-w-0 items-baseline gap-2 rounded px-2 py-1 text-left hover:bg-muted" onclick={() => addContributor(c.email)}><span class="truncate">{c.name}</span><span class="truncate text-xs text-muted-foreground">{c.email}</span></button></li>
					{/each}
				</ul>
			{/if}
			<p id="np-people-msg" class="text-xs {errors.contributor ? 'text-destructive' : 'text-muted-foreground'}">{errors.contributor ?? "Each gets an invitation by email and joins as an Editor. You can change roles later."}</p>
		</div>
		{#if errors.form}<p class="text-sm text-destructive" role="alert">{errors.form}</p>{/if}
	</form>
	{#snippet actions()}
		{#if busy}<span class="mr-auto self-center text-sm text-muted-foreground" aria-live="polite">Creating Project …</span>{/if}
		<Button onclick={onclose} disabled={busy}>Cancel</Button>
		<Button variant="primary" type="submit" form="np-form" disabled={busy}>Create Project</Button>
	{/snippet}
</Dialog>
