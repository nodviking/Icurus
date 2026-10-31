import { api } from "./client";
import { session } from "./session.svelte";

export interface Note {
	id: number;
	kind: string;
	text: string;
	link: string;
	project_id: string | null;
	created_at: string;
	read: boolean;
}

/** The signed-in person's notifications (AC-02), refreshed on focus and every minute. */
class Notes {
	items = $state<Note[]>([]);
	unread = $state(0);
	loaded = $state(false);
	private timer: ReturnType<typeof setInterval> | null = null;

	start() {
		if (this.timer) return;
		void this.load();
		this.timer = setInterval(() => void this.load(), 60_000);
		window.addEventListener("focus", () => void this.load());
	}
	async load(tab = "all") {
		if (!session.user) return;
		const r = await api.get<{ items: Note[]; unread: number }>(`/me/notifications?tab=${tab}&limit=50`).catch(() => null);
		if (r) {
			if (tab === "all") this.items = r.items;
			this.unread = r.unread;
			this.loaded = true;
		}
		return r?.items ?? [];
	}
	async read(ids?: number[]) {
		await api.post("/me/notifications/read", { ids: ids ?? null });
		for (const n of this.items) if (!ids || ids.includes(n.id)) n.read = true;
		this.unread = ids ? Math.max(0, this.unread - ids.length) : 0;
	}
}

export const notes = new Notes();
