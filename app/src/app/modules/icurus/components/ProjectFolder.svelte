<script lang="ts">
	import Icon from "$fanwit/icons/Icon.svelte";
	import { getKernel } from "$fanwit/ui.svelte";
	import Avatar from "./Avatar.svelte";
	import GradeBadge from "./GradeBadge.svelte";
	import { nav } from "../nav/nav.svelte";
	import type { ProjectSummary } from "../api/types";
	import { ago } from "../format";

	/**
	 * A Project on Home, drawn as a folder: its picture peeks out of the folder and rises on hover.
	 * Under it the name and a menu, the number of Results and the last activity, the members and
	 * shortcuts to the Results and the Project settings (Owners also get the activity log).
	 */
	let { p }: { p: ProjectSummary } = $props();
	const k = getKernel();
	let menu = $state(false);
	const href = $derived(nav.projectHref(p.id));
	const owner = $derived(p.role === "owner");
	async function copyLink() {
		menu = false;
		await navigator.clipboard.writeText(new URL(href, location.href).href);
		k.sys.notify.toast("Link to the Project copied");
	}
	const icon = "flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground";
</script>

<div class="group relative flex flex-col">
	<a {href} class="relative block h-[150px] rounded-xl outline-offset-4" aria-label="Open {p.name}">
		<span class="absolute top-0 left-3 h-6 w-[38%] rounded-t-lg border border-b-0 bg-sidebar"></span>
		<span class="absolute inset-x-0 top-5 bottom-0 rounded-xl border bg-sidebar"></span>
		<span class="absolute inset-x-5 top-7 h-[72px] overflow-hidden rounded-md border border-white/10 bg-[linear-gradient(135deg,#2C4A3A_0%,#3D5A40_30%,#2B3F5C_60%,#1F2C44_100%)] shadow-md transition-transform duration-200 group-hover:-translate-y-2"><span class="absolute top-2 left-[18%] h-8 w-16 rounded-[50%] bg-primary/30 blur-sm"></span><span class="absolute top-3 right-[22%] h-6 w-10 rounded-[50%] bg-emerald-300/20 blur-sm"></span></span>
		<span class="absolute inset-x-0 bottom-0 flex h-[96px] items-end justify-between rounded-xl border border-t-white/10 bg-muted p-3 shadow-[0_-8px_24px_-12px_rgba(0,0,0,0.6)] transition-colors group-hover:border-primary/40">
			{#if p.demo}<span class="rounded-full border px-2 text-[11px] text-muted-foreground">Demo</span>{:else}<span></span>{/if}
			{#if p.last_grade}<GradeBadge grade={p.last_grade} size="sm" />{/if}
		</span>
	</a>
	<div class="mt-1 rounded-b-xl px-1 pt-2">
		<div class="flex items-center gap-2">
			<a {href} class="min-w-0 flex-1 truncate text-[14px] font-medium hover:underline">{p.name}</a>
			<div class="relative">
				<button class={icon} aria-label="Project menu for {p.name}" aria-haspopup="menu" aria-expanded={menu} onclick={() => (menu = !menu)}><Icon name="ellipsis" size={16} /></button>
				{#if menu}
					<div class="absolute top-8 right-0 z-30 w-52 rounded-lg border bg-popover p-1 text-sm shadow-lg" role="menu">
						<a role="menuitem" class="block rounded-md px-2.5 py-1.5 hover:bg-muted" {href}>Open</a>
						<a role="menuitem" class="block rounded-md px-2.5 py-1.5 hover:bg-muted" href="/projects/{p.id}/paper">Open the Paper</a>
						<a role="menuitem" class="block rounded-md px-2.5 py-1.5 hover:bg-muted" href="/projects/{p.id}/settings/general">Project settings</a>
						<button role="menuitem" class="block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-muted" onclick={copyLink}>Copy link</button>
					</div>
				{/if}
			</div>
		</div>
		<div class="mt-0.5 flex items-center gap-2">
			<p class="min-w-0 flex-1 truncate text-[12px] text-muted-foreground">{p.result_count} {p.result_count === 1 ? "Result" : "Results"} · {ago(p.last_activity)}</p>
			{#if owner}<a href="/projects/{p.id}/settings/audit" class="shrink-0 rounded-md border px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-muted hover:text-foreground">Activity log</a>{/if}
		</div>
		<div class="mt-2 flex items-center gap-1">
			<div class="flex -space-x-1.5">{#each p.members.slice(0, 4) as m (m.id)}<Avatar user={m} size={22} ring />{/each}</div>
			<span class="flex-1"></span>
			<a href={nav.projectHref(p.id, { left: "results" })} class="flex h-7 w-7 items-center justify-center rounded-md text-primary hover:bg-muted" title="Results" aria-label="Results of {p.name}"><Icon name="chart-no-axes-column" size={15} /></a>
			<a href="/projects/{p.id}/settings/general" class={icon} title="Project settings" aria-label="Settings of {p.name}"><Icon name="settings" size={15} /></a>
		</div>
	</div>
</div>

<svelte:window onpointerdown={(e) => menu && !(e.target as HTMLElement).closest("[role=menu],[aria-haspopup=menu]") && (menu = false)} />
