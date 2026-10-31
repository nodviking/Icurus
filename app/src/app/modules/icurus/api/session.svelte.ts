import { api, ApiError, endSession } from "./client";
import type { User } from "./types";

/** The signed-in user, or null. `ready` turns true after the first check. */
class Session {
	user = $state<User | null>(null);
	ready = $state(false);
	error = $state<ApiError | null>(null);

	async refresh() {
		try {
			this.user = await api.get<User>("/auth/me");
			this.error = null;
		} catch (e) {
			this.user = null;
			this.error = e instanceof ApiError && e.status !== 401 ? e : null;
		} finally {
			this.ready = true;
		}
	}

	async signOut() {
		await api.post("/auth/logout").catch(() => {});
		await endSession();
		this.user = null;
	}
}

export const session = new Session();
