import { untrack } from "svelte";
import { api, ApiError } from "../../api/client";
import type { Grade } from "../../api/types";
import { data, type ProjectEvent } from "../data.svelte";

export interface Block {
	id: string;
	type: "heading" | "paragraph" | "list" | "quote" | "figure" | "table" | "methods" | "reference" | "divider";
	position: number;
	content: Record<string, unknown> & { text?: string; level?: number; caption?: string; number?: number; sentences?: { text: string; cites: string[] }[]; generated?: boolean; source?: string; items?: string[] };
	result_id: string | null;
	updated_at: string;
	lock: { user_id: string; name: string; initials: string } | null;
	figure: { id: string; title: string; version: number; grade: Grade | null; status: string; after_checks_km2: number | null; preview_url: string | null; reasons: string[] } | null;
	newer: { id: string; version: number; grade: Grade | null; threshold: number | null } | null;
}

/** The Project's Paper (WS-11), kept in step with other members over the event stream. */
class Paper {
	title = $state("");
	authors = $state<string[]>([]);
	blocks = $state<Block[] | null>(null);
	error = $state<string | null>(null);
	private pid: string | null = null;
	private bound = false;
	private heartbeat: ReturnType<typeof setInterval> | null = null;
	editing = $state<string | null>(null);

	open(pid: string) {
		if (!this.bound) {
			this.bound = true;
			data.listeners.add((e) => this.onEvent(e));
		}
		if (this.pid === pid && this.blocks) return;
		this.pid = pid;
		void this.load();
	}

	async load() {
		if (!this.pid) return;
		try {
			const p = await api.get<{ title: string; authors: string[]; blocks: Block[] }>(`/projects/${this.pid}/paper`);
			this.title = p.title;
			this.authors = p.authors;
			// keep the block being edited as typed: a reload never overwrites local text
			const editing = untrack(() => this.editing);
			const local = editing ? untrack(() => this.blocks?.find((b) => b.id === editing)) : null;
			this.blocks = p.blocks.map((b) => (local && b.id === local.id ? { ...b, content: local.content } : b));
		} catch (e) {
			this.error = e instanceof ApiError ? e.message : String(e);
		}
	}

	async add(type: Block["type"], opts: { after?: string | null; result_id?: string; content?: Record<string, unknown> } = {}) {
		const b = await api.post<Block>(`/projects/${this.pid}/paper/blocks`, { type, after: opts.after ?? null, result_id: opts.result_id ?? null, content: opts.content ?? {} });
		await this.load();
		return b;
	}

	async setTitle(t: string) {
		this.title = t;
		await api.put(`/projects/${this.pid}/paper/title`, { title: t });
	}

	/** Takes the block's lock and keeps it while editing (WS-11.e). */
	async begin(b: Block): Promise<boolean> {
		try {
			await api.post(`/projects/${this.pid}/paper/blocks/${b.id}/lock`);
		} catch {
			return false;
		}
		this.editing = b.id;
		if (this.heartbeat) clearInterval(this.heartbeat);
		this.heartbeat = setInterval(() => void api.post(`/projects/${this.pid}/paper/blocks/${b.id}/lock`).catch(() => {}), 30000);
		return true;
	}

	async end(b: Block, content?: Record<string, unknown>) {
		if (this.heartbeat) clearInterval(this.heartbeat);
		this.heartbeat = null;
		if (content) await api.patch(`/projects/${this.pid}/paper/blocks/${b.id}`, { content }).catch(() => {});
		await api.del(`/projects/${this.pid}/paper/blocks/${b.id}/lock`).catch(() => {});
		if (this.editing === b.id) this.editing = null;
	}

	async patch(b: Block, body: Record<string, unknown>) {
		await api.patch(`/projects/${this.pid}/paper/blocks/${b.id}`, body);
		await this.load();
	}

	async remove(b: Block) {
		await api.del(`/projects/${this.pid}/paper/blocks/${b.id}`);
		await this.load();
	}

	private onEvent(e: ProjectEvent) {
		if (e.type === "paper_changed" && !(this.editing && e.block === this.editing)) void this.load();
		if (e.type === "paper_lock" && this.blocks) {
			const b = this.blocks.find((x) => x.id === e.block);
			const u = e.user as { id: string; name: string; initials: string } | null | undefined;
			if (b) b.lock = u ? { user_id: u.id, name: u.name, initials: u.initials } : null;
		}
	}
}

export const paper = new Paper();
