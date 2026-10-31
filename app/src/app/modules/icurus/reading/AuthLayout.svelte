<script lang="ts">
	import type { Snippet } from "svelte";
	import WindowControls from "$fanwit/workbench/WindowControls.svelte";
	import Logo from "../components/Logo.svelte";
	import Globe from "../components/Globe.svelte";

	/**
	 * Sign in and Create account (AU-01, AU-02): one card split in two, the form on the left and a
	 * slowly turning Earth on the right, under a quiet top bar with the reading links.
	 */
	let { children }: { children: Snippet } = $props();
	const link = "rounded-lg px-3 py-1.5 text-[13px] text-foreground/75 transition-colors hover:bg-muted hover:text-foreground";
</script>

<div class="flex h-full flex-col overflow-y-auto bg-frame text-foreground">
	<header class="shrink-0" style:padding-top="var(--icu-traffic, 0px)" data-tauri-drag-region>
		<div class="mx-auto flex h-16 max-w-[1280px] items-center gap-2 pr-2" style:padding-left="max(24px, var(--fw-titlebar-inset, 0px))" data-tauri-drag-region>
			<a href="/" class="text-[17px]" aria-label="ICURUS home"><Logo size={24} label /></a>
			<span class="h-full flex-1" data-tauri-drag-region></span>
			<nav class="hidden items-center gap-1 sm:flex" aria-label="Reading">
				<a class={link} href="/methods">Methods</a>
				<a class={link} href="/status">Status</a>
				<a class={link} href="/legal/data-licences">Data licences</a>
			</nav>
			<WindowControls />
		</div>
	</header>
	<main class="flex flex-1 items-center justify-center px-4 pt-2 pb-8 md:px-8">
		<div class="grid w-full max-w-[1200px] overflow-hidden rounded-3xl border bg-background shadow-[0_40px_120px_-40px_rgba(0,0,0,0.8)] md:min-h-[640px] md:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
			<section class="flex flex-col justify-center px-6 py-10 sm:px-12 lg:px-16">
				<div class="w-full max-w-[420px]">
					<div class="mb-10 text-[18px]"><Logo size={26} label /></div>
					{@render children()}
				</div>
			</section>
			<aside class="relative hidden overflow-hidden border-l bg-stage md:block" aria-hidden="true">
				<div class="absolute top-[22%] left-[12%] h-[140%] w-[140%]"><Globe center={[30, 20]} zoom={2.6} controls={false} /></div>
				<div class="pointer-events-none absolute inset-0 bg-[linear-gradient(115deg,var(--stage)_20%,transparent_60%)]"></div>
				<div class="pointer-events-none absolute inset-0 flex flex-col justify-between p-12 lg:p-14">
					<h2 class="text-4xl leading-[1.05] font-semibold tracking-tight text-white lg:text-5xl">Understand<br />our planet<span class="mt-2 block text-2xl font-medium text-white/60 lg:text-3xl">with the power of AI.</span></h2>
					<div>
						<span class="mb-4 block h-0.5 w-9 rounded-full bg-primary"></span>
						<p class="text-[15px] leading-relaxed text-white/80">Satellite data. Computed numbers.<br />Evidence you can check.</p>
					</div>
				</div>
				<p class="absolute right-3 bottom-3 rounded-md bg-black/50 px-2 py-0.5 text-[10px] text-white/60 backdrop-blur">Sentinel-2 cloudless 2021 by EOX (contains modified Copernicus Sentinel data)</p>
			</aside>
		</div>
	</main>
</div>
