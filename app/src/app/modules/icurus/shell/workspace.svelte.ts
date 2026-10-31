import { api, ApiError } from "../api/client";
import { nav } from "../nav/nav.svelte";
import { threads } from "../workspace/threads.svelte";

/**
 * Independent chats have no Project; their Regions, uploads and land Results live in the user's
 * personal workspace, which the server owns and never lists. The app opens it at /chat.
 */
class PersonalWorkspace {
	id = $state<string | null>(null);
	error = $state<ApiError | null>(null);
	private loading: Promise<string | null> | null = null;

	load(): Promise<string | null> {
		if (this.id) return Promise.resolve(this.id);
		this.loading ??= api
			.get<{ id: string }>("/me/workspace")
			.then((w) => {
				this.error = null;
				nav.personalId = w.id;
				return (this.id = w.id);
			})
			.catch((e) => {
				this.error = e instanceof ApiError ? e : new ApiError(0, "unknown", String(e));
				return null;
			})
			.finally(() => (this.loading = null));
		return this.loading;
	}
}

export const workspace = new PersonalWorkspace();

/** The one New Chat action: a fresh conversation in the Project on screen, otherwise an independent one. */
export function newChat() {
	return nav.isCanvas && threads.ready ? threads.newThread() : nav.go("/chat?new=1");
}
