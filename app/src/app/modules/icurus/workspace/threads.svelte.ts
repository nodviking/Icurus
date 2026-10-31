import { api, ApiError, request } from "../api/client";
import type { MessageT, Mode, ThreadFull, ThreadSummary } from "../api/types";
import { data, type ProjectEvent } from "./data.svelte";
import { nav } from "../nav/nav.svelte";
import { ui } from "../ui.svelte";
import { stage } from "./stage/stage-state.svelte";

const LAST_KEY = "icurus.lastThread";
const LOAD_TIMEOUT_MS = 20000;
const urlThread = () => nav.ws.thread?.split(".")[0] ?? null;

function lastThreads(): Record<string, string> {
	try {
		return JSON.parse(localStorage.getItem(LAST_KEY) ?? "{}") as Record<string, string>;
	} catch {
		return {};
	}
}

/**
 * Threads of the open Project, or of the user's independent chats. The URL says which conversation
 * is open and the server holds what is in it: messages arrive live over the event stream and are
 * fetched again whenever the stream may have missed something.
 */
class Threads {
	list = $state<ThreadSummary[] | null>(null);
	open = $state<ThreadFull | null>(null);
	error = $state<string | null>(null);
	sending = $state(false);
	/** Reactive: a page reloaded on a conversation asks for it as soon as the Project is known. */
	private projectId = $state<string | null>(null);
	private bound = false;
	/** Only the newest load may fill `open`: an earlier, slower one is about a conversation left behind. */
	private loadSeq = 0;

	get ready() {
		return !!this.projectId;
	}

	bind() {
		if (this.bound) return;
		this.bound = true;
		data.listeners.add((e) => this.onEvent(e));
	}

	/** Coming back to the same Project also refetches: its Thread list may have changed meanwhile. */
	reset(projectId: string) {
		if (this.projectId !== projectId) {
			this.projectId = projectId;
			this.list = null;
			this.open = null;
			this.error = null;
		}
		this.bind();
		void this.loadList();
	}

	async loadList() {
		const pid = this.projectId;
		if (!pid) return;
		const list = await api.get<ThreadSummary[]>(`/projects/${pid}/threads`).catch(() => this.list ?? []);
		if (this.projectId === pid) this.list = list;
	}

	async load(id: string) {
		const pid = this.projectId;
		if (!pid) return;
		const seq = ++this.loadSeq;
		this.error = null;
		try {
			const t = await request<ThreadFull>("GET", `/projects/${pid}/threads/${id}`, undefined, { signal: AbortSignal.timeout(LOAD_TIMEOUT_MS) });
			if (seq !== this.loadSeq || this.projectId !== pid) return;
			// messages that arrived over the stream while this was on its way stay
			const fresher = this.open?.id === id ? this.open.messages.filter((m) => !t.messages.some((x) => x.id === m.id)) : [];
			this.open = { ...t, messages: [...t.messages, ...fresher].sort((a, b) => a.seq - b.seq) };
			const row = this.list?.find((x) => x.id === id);
			if (row) row.unread = false;
		} catch (e) {
			if (seq !== this.loadSeq) return;
			if (this.open?.id !== id) this.open = null;
			this.error = e instanceof ApiError ? e.message : "This conversation could not load.";
		}
	}

	/** DQ-1: a question goes into the conversation in the URL, or a new private one. */
	async ask(text: string, regionId?: string | null, mode: Mode = "base", targets: { frame: string; text: string }[] = []) {
		const pid = this.projectId;
		if (!pid) return;
		this.sending = true;
		this.error = null;
		const startedOn = urlThread();
		try {
			let tid = startedOn;
			if (!tid) {
				const t = await api.post<ThreadSummary>(`/projects/${pid}/threads`, { reuse_empty: true });
				tid = t.id;
				if (urlThread() === null && this.projectId === pid) {
					this.open = { ...t, messages: [], people: {} };
					this.list = [t, ...(this.list ?? []).filter((x) => x.id !== t.id)];
				}
			}
			// a mode sends the question to the research pipeline (ICU-BE-003 API-087, G-34)
			const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
			const m = await api.post<MessageT & { answer_id?: string; reply?: MessageT }>(`/projects/${pid}/threads/${tid}/messages`, { text, region_id: regionId ?? null, mode, tz, targets, auto_run: mode === "deep" && ui.autoRunDeep });
			this.upsert(m);
			if (m.reply) this.upsert(m.reply);
			// the user may have moved to another conversation while this was sent: they stay there
			if (urlThread() === startedOn && this.projectId === pid) await nav.set({ thread: tid });
		} finally {
			this.sending = false;
		}
	}

	async choose(m: MessageT, choice: string) {
		if (!this.projectId) return;
		this.upsert({ ...m, data: { ...m.data, chosen: choice } });
		await api.post(`/projects/${this.projectId}/threads/${m.thread_id}/messages/${m.id}/choose`, { choice });
	}

	/**
	 * New Chat: a new conversation on the server with its own id, then nothing of the previous one is
	 * left on screen. A run still going in the old conversation carries on there. If the conversation
	 * on screen is already new and empty, it is the new chat.
	 */
	async newThread(opts: { replace?: boolean } = {}) {
		const pid = this.projectId;
		if (!pid) return;
		this.clearWork();
		if (this.open && !this.open.messages.length && this.open.id === urlThread()) {
			ui.askFocus++;
			return;
		}
		const t = await api.post<ThreadSummary>(`/projects/${pid}/threads`, { reuse_empty: true });
		if (this.projectId !== pid) return;
		this.loadSeq++;
		this.open = { ...t, messages: [], people: {} };
		this.list = [t, ...(this.list ?? []).filter((x) => x.id !== t.id)];
		this.error = null;
		await nav.set({ thread: t.id, sel: null, drawer: null, split: null, map: false, left: null }, opts);
		ui.askFocus++;
	}

	/** What belongs to the conversation being left: chips, plans under edit, the answer on the map. */
	clearWork() {
		ui.askRegion = null;
		ui.askTarget = null;
		ui.composerText = null;
		ui.drawFor = null;
		ui.draftPlan = null;
		ui.editPlan = null;
		stage.answerGeo = null;
	}

	remember(projectId: string, threadId: string) {
		try {
			localStorage.setItem(LAST_KEY, JSON.stringify({ ...lastThreads(), [projectId]: threadId }));
		} catch {
			/* private window: a reload still has the URL */
		}
	}

	/** The conversation to reopen in this Project, if it still exists. */
	lastActive(projectId: string): string | null {
		const id = lastThreads()[projectId];
		return id && this.list?.some((t) => t.id === id) ? id : null;
	}

	async share(confirm: boolean, notify = true) {
		if (!this.projectId || !this.open) return;
		const t = await api.patch<ThreadSummary>(`/projects/${this.projectId}/threads/${this.open.id}`, { visibility: this.open.visibility === "shared" ? "private" : "shared", confirm, notify });
		this.open = { ...this.open, ...t };
		void this.loadList();
	}

	private upsert(m: MessageT) {
		if (!this.open || this.open.id !== m.thread_id) return;
		const i = this.open.messages.findIndex((x) => x.id === m.id);
		if (i < 0) this.open.messages = [...this.open.messages, m].sort((a, b) => a.seq - b.seq);
		else this.open.messages[i] = m;
	}

	private onEvent(e: ProjectEvent) {
		// the stream dropped or the window slept: fetch what may have been missed
		if (e.type === "stale") {
			void this.loadList();
			const id = this.open?.id;
			if (id) void this.load(id);
			return;
		}
		if (e.type !== "message") return;
		const m = e.message as MessageT;
		if (this.open?.id === e.thread) {
			this.upsert(m);
			if (typeof e.status === "string" && this.open) this.open.status = e.status;
			if (typeof e.title === "string" && this.open) this.open.title = e.title;
		}
		// a question may create Regions (place and buffer): the stage and panels show them at once
		if (m.kind === "plan" || (m.kind === "understanding" && m.data.slots?.some((s) => s.label === "Place"))) void data.loadRegions();
		if (m.kind === "answer" && m.data.result_id) void data.loadResults().then(() => data.loadLayers());
		const t = this.list?.find((x) => x.id === e.thread);
		if (t) {
			t.status = (e.status as string) ?? t.status;
			t.title = (e.title as string) ?? t.title;
			t.last = { text: (m.text || m.kind).slice(0, 140), author_id: m.author_id, role: m.role };
			t.updated_at = m.created_at;
			if (this.open?.id !== t.id && t.visibility === "shared") t.unread = true;
			this.list = [t, ...this.list!.filter((x) => x.id !== t.id)];
		} else void this.loadList();
	}
}

export const threads = new Threads();
