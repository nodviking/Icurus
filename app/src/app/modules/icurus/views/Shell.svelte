<script lang="ts">
	import { getKernel } from "$fanwit/ui.svelte";
	import { nav } from "../nav/nav.svelte";
	import { session } from "../api/session.svelte";
	import { configureApi, startSession } from "../api/client";
	import WorkspaceShell from "../workspace/WorkspaceShell.svelte";
	import IndependentShell from "../workspace/IndependentShell.svelte";
	import Landing from "../reading/pages/Landing.svelte";
	import Login from "../reading/pages/Login.svelte";
	import Signup from "../reading/pages/Signup.svelte";
	import Verify from "../reading/pages/Verify.svelte";
	import Welcome from "../reading/pages/Welcome.svelte";
	import Reset from "../reading/pages/Reset.svelte";
	import ResetToken from "../reading/pages/ResetToken.svelte";
	import Invite from "../reading/pages/Invite.svelte";
	import Home from "../reading/pages/Home.svelte";
	import System from "../reading/pages/System.svelte";
	import Methods from "../reading/pages/Methods.svelte";
	import Status from "../reading/pages/Status.svelte";
	import Legal from "../reading/pages/Legal.svelte";
	import Snapshot from "../reading/pages/Snapshot.svelte";
	import Notifications from "../reading/pages/Notifications.svelte";
	import Settings from "../reading/pages/Settings.svelte";
	import Help from "../reading/pages/Help.svelte";
	import SessionExpired from "../workspace/SessionExpired.svelte";
	import KeyboardHelp from "../workspace/KeyboardHelp.svelte";
	import ShowcaseModal from "../workspace/ShowcaseModal.svelte";
	import { back } from "../shell/back.svelte";

	/**
	 * The whole ICURUS window: picks the page for the current route and enforces access (IA-R1:
	 * signed-out visitors go to /login?next=, signed-in visitors skip the signed-out pages).
	 */
	const k = getKernel();
	if (k.host.kind === "tauri") {
		configureApi({
			base: String(k.sys.settings.get("icurus.api.url") ?? "http://localhost:8000"),
			client: "desktop",
			token: () => (k.sys.settings.get("icurus.auth.token") as string) || null,
			saveToken: (t) => k.sys.settings.set("icurus.auth.token", t ?? "")
		});
	}
	void session.refresh();

	// icurus:// links (desktop): the Google sign-in hand-off, or any ICURUS path, which opens that state (IA-R2)
	$effect(() => {
		const off = k.events.on("app:uri" as never, ((e: { module: string; path: string; params: Record<string, string> }) => {
			if (e.module === "auth" && e.path === "callback" && e.params.token) {
				void startSession<{ next?: string }>("/auth/handoff", { token: e.params.token }).then(async (r) => {
					await session.refresh();
					await nav.go(r.next ?? "/home", { replace: true });
				}, (err) => k.sys.notify.error(err));
				return;
			}
			const q = new URLSearchParams(e.params).toString();
			void nav.go(`/${[e.module, e.path].filter(Boolean).join("/")}${q ? `?${q}` : ""}`);
		}) as never);
		return () => off.dispose();
	});

	const m = $derived(nav.match);
	const area = $derived(m.route.area);
	$effect(() => {
		k.context.set("icurus.area", area);
	});
	$effect(() => {
		if (!session.ready) return;
		const here = nav.url.pathname + nav.url.search;
		const access = m.route.access;
		if ((access === "in" || access === "member") && !session.user) void nav.go(`/login?next=${encodeURIComponent(here)}`, { replace: true });
		else if (access === "out" && session.user && m.route.id !== "reset.token") void nav.go("/home", { replace: true });
	});
	// standalone pages return to the last Home or Project canvas
	$effect(() => {
		if (m.route.id === "home" || nav.isCanvas) back.remember(nav.url.pathname + nav.url.search);
	});
	// macOS keeps its native traffic lights over the top left corner of the frameless window
	const lights = k.host.platform === "macos" && k.host.caps.nativeWindows;
	const blocked = $derived(!session.ready || ((m.route.access === "in" || m.route.access === "member") && !session.user));
</script>

<div class="h-full w-full" style:--fw-titlebar-inset={lights ? "78px" : "0px"} style:--icu-traffic={lights ? "26px" : "0px"}>
	{#if blocked}
		<div class="h-full bg-background"></div>
	{:else if m.route.id === "chat"}
		<IndependentShell />
	{:else if area === "WS"}
		<WorkspaceShell projectId={m.params.id} />
	{:else if m.route.id === "landing"}
		<Landing />
	{:else if m.route.id === "login"}
		<Login />
	{:else if m.route.id === "signup"}
		<Signup />
	{:else if m.route.id === "signup.verify"}
		<Verify />
	{:else if m.route.id === "signup.welcome"}
		<Welcome />
	{:else if m.route.id === "reset"}
		<Reset />
	{:else if m.route.id === "reset.token"}
		<ResetToken token={m.params.token} />
	{:else if m.route.id === "invite"}
		<Invite token={m.params.token} />
	{:else if m.route.id === "home"}
		<Home />
	{:else if m.route.id === "maintenance"}
		<System kind="maintenance" />
	{:else if m.route.id === "notfound"}
		<System kind="notfound" />
	{:else if m.route.id === "snapshot"}
		<Snapshot token={m.params.token} />
	{:else if m.route.id === "notifications"}
		<Notifications />
	{:else if m.route.id === "settings"}
		<Settings section={m.params.section} />
	{:else if m.route.id === "help"}
		<Help section={m.params.section} page={m.params.page ?? null} />
	{:else if m.route.id === "status"}
		<Status />
	{:else if m.route.id === "legal"}
		<Legal page={m.params.page} />
	{:else if m.route.id === "methods.check"}
		<Methods kind="checks" id={m.params.cc} />
	{:else if m.route.id === "methods.tool"}
		<Methods kind="tools" id={m.params.tool} />
	{:else if m.route.id === "methods.data"}
		<Methods kind="data" id={m.params.collection} />
	{:else}
		<Methods />
	{/if}
	<KeyboardHelp />
	<SessionExpired />
	<ShowcaseModal />
</div>
