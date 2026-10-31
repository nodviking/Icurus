import { untrack } from "svelte";
import { api, apiBase, apiClient, apiToken } from "../api/client";
import type { Job, Layer, Region, ResultFull, ResultSummary } from "../api/types";
import { jobs } from "./jobs.svelte";

/**
 * The open Project's shared data (Regions, Results, Layers, jobs) and its event stream
 * (WS /projects/{id}/events). Events refresh exactly what changed.
 */
class ProjectData {
	projectId = $state<string | null>(null);
	regions = $state<Region[] | null>(null);
	results = $state<ResultSummary[] | null>(null);
	layers = $state<Layer[] | null>(null);
	full = $state<Record<string, ResultFull>>({});
	/** Layers ready during a run, shown before the Result completes (§5.3). */
	partial = $state<Record<string, { title: string; url: string | null; style: Layer["style"] }[]>>({});
	presence = $state<Record<string, { id: string; name: string; initials: string; sel?: string | null }>>({});
	connected = $state(true);
	/** A cited field highlighted in the Inspector while its citation is hovered (WS-02.j). */
	highlight = $state<string | null>(null);
	private ws: WebSocket | null = null;
	private retry = 0;
	private closed = false;
	private lastSeen = Date.now();
	private watching = false;
	listeners = new Set<(e: ProjectEvent) => void>();

	open(id: string) {
		if (this.projectId === id) return;
		this.close();
		this.projectId = id;
		this.closed = false;
		this.regions = this.results = this.layers = null;
		this.full = {};
		this.partial = {};
		this.presence = {};
		jobs.clear();
		void this.loadAll();
		this.connect();
		this.watchWindow();
	}

	/** A sleeping laptop or background tab can lose events without closing the socket. */
	private watchWindow() {
		if (this.watching || typeof document === "undefined") return;
		this.watching = true;
		document.addEventListener("visibilitychange", () => {
			if (document.visibilityState !== "visible") {
				this.lastSeen = Date.now();
				return;
			}
			if (Date.now() - this.lastSeen > 30000) this.refresh();
		});
	}

	/** Everything the stream may have missed, fetched again. */
	refresh() {
		if (!this.projectId) return;
		void this.loadAll();
		for (const l of this.listeners) l({ type: "stale" });
	}

	close() {
		this.closed = true;
		this.ws?.close();
		this.ws = null;
		this.projectId = null;
	}

	private base() {
		return `/projects/${this.projectId}`;
	}

	async loadAll() {
		await Promise.all([this.loadRegions(), this.loadResults(), this.loadLayers(), this.loadJobs()]);
	}
	async loadRegions() {
		if (this.projectId) this.regions = await api.get<Region[]>(`${this.base()}/regions`).catch(() => this.regions ?? []);
	}
	async loadResults() {
		if (this.projectId) this.results = await api.get<ResultSummary[]>(`${this.base()}/results`).catch(() => this.results ?? []);
	}
	async loadLayers() {
		if (this.projectId) this.layers = await api.get<Layer[]>(`${this.base()}/layers`).catch(() => this.layers ?? []);
	}
	async loadJobs() {
		if (!this.projectId) return;
		const list = await api.get<Job[]>(`${this.base()}/jobs`).catch(() => [] as Job[]);
		jobs.list = list.map((j) => ({ id: j.id, title: j.title, status: j.status === "done" ? "done" : (j.status as never), progress: j.progress, result_id: j.result_id, log: j.log, created_at: j.created_at }));
	}

	/** Never subscribes the caller: effects may call it without re-running when the cache fills. */
	async result(id: string, force = false): Promise<ResultFull> {
		const cached = untrack(() => (this.projectId ? this.full[id] : undefined));
		if (!untrack(() => this.projectId)) throw new Error("No Project is open.");
		if (!force && cached && ["complete", "failed", "cancelled"].includes(cached.status)) return cached;
		const r = await api.get<ResultFull>(`${untrack(() => this.base())}/results/${encodeURIComponent(id)}`);
		this.full = { ...this.full, [id]: r };
		return r;
	}

	region(id: string | null | undefined) {
		return this.regions?.find((r) => r.id === id) ?? null;
	}

	/** Tile URLs from the API are relative to it. */
	tileUrl(url: string) {
		return url.startsWith("http") ? url : `${apiBase()}${url}`;
	}

	private connect() {
		if (!this.projectId || this.closed) return;
		const base = apiBase();
		const origin = base.startsWith("http") ? base.replace(/^http/, "ws") : `${location.origin.replace(/^http/, "ws")}${base}`;
		// browsers cannot set headers on a WebSocket: the desktop passes its token as a parameter
		const tok = apiClient() === "desktop" ? apiToken() : null;
		const ws = new WebSocket(`${origin}${this.base()}/events${tok ? `?token=${encodeURIComponent(tok)}` : ""}`);
		this.ws = ws;
		ws.onopen = () => {
			this.connected = true;
			if (this.retry) this.refresh();
			this.retry = 0;
		};
		ws.onmessage = (m) => {
			try {
				this.handle(JSON.parse(m.data) as ProjectEvent);
			} catch {
				/* a malformed event is ignored */
			}
		};
		ws.onclose = (e) => {
			if (this.closed || this.ws !== ws) return;
			if (e.code === 4403) return;
			this.connected = false;
			this.retry = Math.min(this.retry + 1, 6);
			setTimeout(() => this.connect(), 500 * 2 ** this.retry);
		};
	}

	sendPresence(sel: string | null) {
		if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "presence", sel }));
	}

	private handle(e: ProjectEvent) {
		for (const l of this.listeners) l(e);
		switch (e.type) {
			case "job_started":
				void this.loadJobs();
				void this.loadResults();
				break;
			case "step_finished":
			case "check_finished": {
				const j = jobs.list.find((x) => x.id === e.job);
				if (j && e.type === "step_finished") {
					j.progress = ((e.index ?? 0) + 1) / (e.total ?? 1);
					j.status = String(e.tool ?? "").startsWith("T-2") || String(e.tool ?? "").startsWith("T-3") ? "checking" : "running";
				}
				if (j) j.log = [...(j.log ?? []), e];
				if (e.result && this.results) {
					const r = this.results.find((x) => x.id === e.result);
					if (r && r.status !== "complete") r.status = j?.status === "checking" ? "checking" : "running";
				}
				break;
			}
			case "layer_ready":
				if (e.result && e.layer) this.partial = { ...this.partial, [e.result]: [...(this.partial[e.result] ?? []), { title: e.layer.title, url: null, style: e.layer.style }] };
				break;
			case "job_finished":
			case "job_failed":
			case "job_cancelled":
				void this.loadJobs();
				void this.loadResults();
				void this.loadLayers();
				if (e.result) void this.result(e.result, true).catch(() => { });
				break;
			case "results_changed":
				void this.loadResults();
				void this.loadLayers();
				break;
			case "presence":
				if (e.user) {
					const p = { ...this.presence };
					if (e.state === "offline") delete p[e.user.id];
					else p[e.user.id] = { ...e.user, sel: e.sel ?? p[e.user.id]?.sel ?? null };
					this.presence = p;
				}
				break;
		}
	}
}

export interface ProjectEvent {
	type: string;
	job?: string;
	result?: string;
	tool?: string;
	title?: string;
	index?: number;
	total?: number;
	seconds?: number;
	cached?: boolean;
	t?: number;
	layer?: { title: string; key: string; style: Layer["style"] };
	check?: { id: string; status: string; reason: string };
	error?: { code: string; message: string; recovery?: string };
	grade?: string;
	user?: { id: string; name: string; initials: string };
	state?: string;
	sel?: string | null;
	[k: string]: unknown;
}

export const data = new ProjectData();
