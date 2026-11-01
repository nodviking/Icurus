import { api } from "../../api/client";
import { data, type ProjectEvent } from "../data.svelte";

export interface CommentT {
	id: string;
	anchor: string;
	lon: number | null;
	lat: number | null;
	cam: { lon: number; lat: number; zoom: number; bearing: number; pitch: number } | null;
	parent_id: string | null;
	author: { id: string; name: string; initials: string };
	text: string;
	deleted: boolean;
	resolved: boolean;
	created_at: string;
}

/** Comments of the open Project (WS-12), refreshed when anyone changes them. */
class Comments {
	all = $state<CommentT[] | null>(null);
	private pid: string | null = null;
	private bound = false;

	open(pid: string) {
		if (!this.bound) {
			this.bound = true;
			data.listeners.add((e: ProjectEvent) => e.type === "comments_changed" && void this.load());
		}
		if (this.pid === pid && this.all) return;
		this.pid = pid;
		void this.load();
	}
	async load() {
		if (this.pid) this.all = await api.get<CommentT[]>(`/projects/${this.pid}/comments`).catch(() => this.all ?? []);
	}
	threads(anchor: string) {
		const list = (this.all ?? []).filter((c) => c.anchor === anchor);
		return list.filter((c) => !c.parent_id).map((root) => ({ root, replies: list.filter((c) => c.parent_id === root.id) }));
	}
	pins() {
		return (this.all ?? []).filter((c) => c.anchor === "point" && !c.parent_id && !c.resolved && !c.deleted);
	}
	async add(body: Record<string, unknown>) {
		const c = await api.post<CommentT>(`/projects/${this.pid}/comments`, body);
		await this.load();
		return c;
	}
	async resolve(c: CommentT, resolved = true) {
		await api.patch(`/projects/${this.pid}/comments/${c.id}`, { resolved });
		await this.load();
	}
}

export const comments = new Comments();
