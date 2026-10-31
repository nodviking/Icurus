import { match } from "../nav/routes";

/** AU-01.b: one sentence naming what the visitor was trying to do, built from the `next` target. */
export function intentFor(next: string | null): string | null {
	if (!next) return null;
	let url: URL;
	try {
		url = new URL(next, "http://x");
	} catch {
		return null;
	}
	const { route } = match(url.pathname);
	if (route.id === "project" && url.searchParams.get("comment")) return "Sign in to open the comment you were sent.";
	if (route.id === "project" && url.searchParams.get("thread")) return "Sign in to open the Thread you were sent.";
	if (route.id === "invite") return "Sign in to answer your invitation.";
	return route.intent ?? null;
}

/** Only same-site paths may be a `next` target. */
export function safeNext(next: string | null): string {
	return next && next.startsWith("/") && !next.startsWith("//") ? next : "/home";
}
