import { nav } from "../nav/nav.svelte";

/**
 * Where the back button of a standalone page (Help, account, settings, reading pages) returns:
 * the last Home or Project canvas URL, kept by the shell as you move through them.
 */
class Back {
	to = $state("/home");

	remember(url: string) {
		this.to = url;
	}
	go(fallback?: string) {
		return nav.go(fallback ?? this.to);
	}
}

export const back = new Back();
