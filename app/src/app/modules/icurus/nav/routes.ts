/**
 * The sitemap (ICU-IA-001 §6) as a route table. Each route names its area (which decides the
 * grammar: reading or tool) and who may open it (IA-R1 sends signed-out visitors to /login?next=).
 */

export type Area = "PB" | "AU" | "AC" | "WS" | "SY";
export type Access = "any" | "out" | "in" | "member";

export interface RouteDef {
	id: string;
	pattern: string;
	area: Area;
	access: Access;
	/** One-sentence intent shown on the sign-in page when IA-R1 redirects here. */
	intent?: string;
}

export const ROUTES: RouteDef[] = [
	{ id: "landing", pattern: "/", area: "PB", access: "any" },
	{ id: "methods", pattern: "/methods", area: "PB", access: "any" },
	{ id: "methods.check", pattern: "/methods/checks/:cc", area: "PB", access: "any" },
	{ id: "methods.tool", pattern: "/methods/tools/:tool", area: "PB", access: "any" },
	{ id: "methods.data", pattern: "/methods/data/:collection", area: "PB", access: "any" },
	{ id: "status", pattern: "/status", area: "PB", access: "any" },
	{ id: "legal", pattern: "/legal/:page", area: "PB", access: "any" },
	{ id: "snapshot", pattern: "/s/:token", area: "PB", access: "any" },

	{ id: "login", pattern: "/login", area: "AU", access: "out" },
	{ id: "signup", pattern: "/signup", area: "AU", access: "out" },
	{ id: "signup.verify", pattern: "/signup/verify", area: "AU", access: "in" },
	{ id: "signup.welcome", pattern: "/signup/welcome", area: "AU", access: "in" },
	{ id: "reset", pattern: "/reset", area: "AU", access: "out" },
	{ id: "reset.token", pattern: "/reset/:token", area: "AU", access: "out" },
	{ id: "invite", pattern: "/invite/:token", area: "AU", access: "any" },

	{ id: "home", pattern: "/home", area: "AC", access: "in", intent: "Sign in to see your Projects." },
	{ id: "notifications", pattern: "/notifications", area: "AC", access: "in", intent: "Sign in to see your notifications." },
	{ id: "help", pattern: "/help", area: "AC", access: "in", intent: "Sign in to see help and your account." },
	{ id: "help", pattern: "/help/:section", area: "AC", access: "in", intent: "Sign in to see help and your account." },
	{ id: "help", pattern: "/help/:section/:page", area: "AC", access: "in", intent: "Sign in to see help and your account." },
	{ id: "settings", pattern: "/settings/:section", area: "AC", access: "in", intent: "Sign in to change your settings." },

	{ id: "project.paper", pattern: "/projects/:id/paper", area: "WS", access: "member", intent: "Sign in to open this Paper." },
	{ id: "project.tool", pattern: "/projects/:id/tools/:tool", area: "WS", access: "member", intent: "Sign in to open this Tool." },
	{ id: "project.settings", pattern: "/projects/:id/settings/:section", area: "WS", access: "member", intent: "Sign in to open Project settings." },
	{ id: "project", pattern: "/projects/:id", area: "WS", access: "member", intent: "Sign in to open this Project." },
	{ id: "chat", pattern: "/chat", area: "WS", access: "in", intent: "Sign in to open your chats." },

	{ id: "maintenance", pattern: "/maintenance", area: "SY", access: "any" }
];

export const NOT_FOUND: RouteDef = { id: "notfound", pattern: "*", area: "SY", access: "any" };

export interface Match {
	route: RouteDef;
	params: Record<string, string>;
}

/** Matches a pathname against the table; unknown paths are SY-01.a. */
export function match(pathname: string): Match {
	const path = pathname.replace(/\/+$/, "") || "/";
	const parts = path.split("/").filter(Boolean);
	for (const route of ROUTES) {
		const pat = route.pattern.split("/").filter(Boolean);
		if (pat.length !== parts.length) continue;
		const params: Record<string, string> = {};
		let ok = true;
		for (let i = 0; i < pat.length; i++) {
			if (pat[i].startsWith(":")) params[pat[i].slice(1)] = decodeURIComponent(parts[i]);
			else if (pat[i] !== parts[i]) {
				ok = false;
				break;
			}
		}
		if (ok) return { route, params };
	}
	return { route: NOT_FOUND, params: {} };
}
