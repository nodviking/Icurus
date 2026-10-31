import { goto } from "$app/navigation";
import { page } from "$app/state";
import { decode, encode, historyFor, patch, type WorkspaceState } from "./url";
import { match } from "./routes";

/**
 * The one way ICURUS moves: the current route and workspace state are read from the URL, and
 * every change goes back into it, pushing or replacing history as ICU-IA-001 §7 says.
 */
class Nav {
	readonly url = $derived(page.url);
	readonly match = $derived(match(page.url.pathname));
	readonly ws = $derived(decode(page.url.searchParams));
	/** The chat and map canvas: of a Project, or of independent chats. */
	readonly isCanvas = $derived(this.match.route.id === "project" || this.match.route.id === "chat");
	/** The user's personal workspace, whose canvas lives at /chat rather than under /projects. */
	personalId = $state<string | null>(null);

	/** Navigates to a path (push), e.g. `/projects/p7?left=threads`. */
	go(href: string, opts: { replace?: boolean } = {}) {
		return goto(href, { replaceState: !!opts.replace, noScroll: this.match.route.area === "WS", keepFocus: this.match.route.area === "WS" });
	}

	/** Changes workspace state on the current route. */
	set(p: Partial<WorkspaceState>, opts: { replace?: boolean } = {}) {
		const prev = this.ws;
		const next = patch(prev, p);
		const mode = historyFor(prev, next);
		if (mode === "none" && !opts.replace) return Promise.resolve();
		const q = encode(next);
		return goto(`${page.url.pathname}${q ? `?${q}` : ""}`, { replaceState: opts.replace || mode === "replace", noScroll: true, keepFocus: true });
	}

	/** Toggles a left panel: clicking the active rail entry closes it (IA §8.2). */
	toggleLeft(left: WorkspaceState["left"]) {
		return this.set({ left: this.ws.left === left ? null : left });
	}

	/** Builds a workspace href for a Project with a state patch, for links. */
	projectHref(id: string, p: Partial<WorkspaceState> = {}) {
		const q = encode(patch(decode(new URLSearchParams()), p));
		const path = id === this.personalId ? "/chat" : `/projects/${encodeURIComponent(id)}`;
		return `${path}${q ? `?${q}` : ""}`;
	}
}

export const nav = new Nav();
