import { api } from "../api/client";
import type { Answer, Finding, SelectionTrace, TaskGraph, WorkerState } from "../api/types";
import { data, type ProjectEvent } from "./data.svelte";

/** A running answer as the Table 18 events describe it, before (and while) its document loads. */
export interface LiveAnswer {
	id: string;
	status: string;
	intent: { kind?: string; targets?: string[]; time?: string; asks?: string[] } | null;
	assumptions: string[];
	plan: { plan?: unknown; reasons?: Record<string, string>; time_s?: number; budget?: Record<string, number> } | null;
	tasks: { id: string; title: string; kind?: string; host: string; state: "running" | "done" | "failed"; progress?: number; message?: string; cached?: boolean }[];
	findings: { id: string; headline: string }[];
	visuals: string[];
	text: Record<string, string>;
	failed: string | null;
}

/**
 * Research answers of the open Project (ICU-BE-003 UI-6, UI-7, UI-18): the live state built from
 * the answer events, the full document, findings and trace loaded on demand, and the workers'
 * states for the Plan sheet and run monitor.
 */
class Answers {
	live = $state<Record<string, LiveAnswer>>({});
	full = $state<Record<string, Answer>>({});
	findings = $state<Record<string, Finding[]>>({});
	traces = $state<Record<string, SelectionTrace>>({});
	plans = $state<Record<string, TaskGraph>>({});
	workers = $state<Record<string, WorkerState>>({});
	private projectId: string | null = null;
	private bound = false;
	private loading = new Map<string, Promise<Answer>>();

	reset(projectId: string) {
		if (!this.bound) {
			this.bound = true;
			data.listeners.add((e) => this.onEvent(e));
		}
		if (this.projectId === projectId) return;
		this.projectId = projectId;
		this.live = {};
		this.full = {};
		this.findings = {};
		this.traces = {};
		this.plans = {};
	}

	private slot(id: string): LiveAnswer {
		return (this.live[id] ??= { id, status: "understanding", intent: null, assumptions: [], plan: null, tasks: [], findings: [], visuals: [], text: {}, failed: null });
	}

	async load(id: string, force = false): Promise<Answer | null> {
		const pid = this.projectId;
		if (!pid) return null;
		if (this.full[id] && !force) return this.full[id];
		// several parts of the page may ask at once: one request answers them all
		let p = this.loading.get(id);
		if (!p) {
			p = api.get<Answer>(`/projects/${pid}/answers/${id}`).finally(() => this.loading.delete(id));
			this.loading.set(id, p);
		}
		const a = await p;
		if (this.projectId !== pid) return null;
		this.full[id] = a;
		// a page opened during a run shows the tasks recorded so far
		if (!TERMINAL.includes(a.status) && a.tasks?.length) {
			const live = this.slot(id);
			if (!live.tasks.length) live.tasks = a.tasks;
			this.live = { ...this.live, [id]: live };
		}
		return a;
	}

	/** Answers still in progress, fetched again: the stream may have missed their end. */
	private refreshRunning() {
		for (const a of Object.values(this.full)) if (!TERMINAL.includes(a.status)) void this.load(a.id, true).catch(() => {});
		for (const l of Object.values(this.live)) if (!TERMINAL.includes(l.status) && !this.full[l.id]) void this.load(l.id, true).catch(() => {});
	}

	async loadFindings(id: string) {
		if (!this.projectId) return [];
		return (this.findings[id] = await api.get<Finding[]>(`/projects/${this.projectId}/answers/${id}/findings`));
	}

	async loadTrace(id: string) {
		if (!this.projectId) return null;
		return (this.traces[id] = await api.get<SelectionTrace>(`/projects/${this.projectId}/answers/${id}/trace`));
	}

	async loadPlan(planId: string) {
		if (!this.projectId) return null;
		return (this.plans[planId] = await api.get<TaskGraph>(`/projects/${this.projectId}/plans/${planId}`));
	}

	async swapChain(planId: string, askIndex: number, chain: string) {
		if (!this.projectId) return;
		this.plans[planId] = await api.patch<TaskGraph>(`/projects/${this.projectId}/plans/${planId}`, { choice: { [String(askIndex)]: chain } });
	}

	async run(planId: string) {
		if (!this.projectId) return;
		await api.post(`/projects/${this.projectId}/plans/${planId}/run`, {});
	}

	async cancel(id: string) {
		if (!this.projectId) return;
		await api.post(`/projects/${this.projectId}/answers/${id}/cancel`, {});
	}

	async rerun(id: string, mode: string) {
		if (!this.projectId) return null;
		return api.post<{ answer_id: string }>(`/projects/${this.projectId}/answers/${id}/rerun`, { mode });
	}

	exportUrl(id: string, format: "md" | "json" | "ipynb" | "pdf") {
		return `/projects/${this.projectId}/answers/${id}/export?format=${format}`;
	}

	visualUrl(visualId: string) {
		return `/projects/${this.projectId}/visuals/${visualId}/image.png`;
	}

	private onEvent(e: ProjectEvent) {
		if (e.type === "stale") return this.refreshRunning();
		if (e.type === "worker_state" && typeof e.worker_id === "string") {
			this.workers = { ...this.workers, [e.worker_id]: e.state as WorkerState };
			return;
		}
		const id = e.answer_id as string | undefined;
		if (!id) return;
		const a = this.slot(id);
		switch (e.type) {
			case "intent_ready":
				a.status = "planning";
				a.intent = e.summary as LiveAnswer["intent"];
				a.assumptions = (e.assumptions as string[]) ?? [];
				break;
			case "plan_ready":
				a.status = "running";
				a.plan = { plan: e.plan, reasons: e.reasons as Record<string, string>, time_s: e.time_s as number, budget: e.budget as Record<string, number> };
				break;
			case "task_started":
				a.tasks = [...a.tasks.filter((t) => t.id !== e.task_id), { id: e.task_id as string, title: (e.title as string) ?? "", kind: e.kind as string, host: (e.host as string) ?? "backend", state: "running" }];
				break;
			case "task_progress":
			case "task_finished":
			case "task_failed": {
				const t = a.tasks.find((x) => x.id === e.task_id) ?? { id: e.task_id as string, title: (e.title as string) ?? "", host: (e.host as string) ?? "backend", state: "running" as const };
				if (e.type === "task_progress") t.progress = e.progress as number;
				else t.state = e.type === "task_finished" ? "done" : "failed";
				t.message = (e.message as string) ?? t.message;
				t.cached = (e.cached as boolean) ?? t.cached;
				a.tasks = [...a.tasks.filter((x) => x.id !== t.id), t];
				break;
			}
			case "finding_ready":
				a.status = "composing";
				a.findings = [...a.findings, { id: e.finding_id as string, headline: e.headline as string }];
				break;
			case "visual_ready":
				a.visuals = [...a.visuals, e.visual_id as string];
				break;
			case "answer_delta":
				a.text = { ...a.text, [e.section as string]: (a.text[e.section as string] ?? "") + (e.text as string) };
				break;
			case "answer_ready":
				a.status = "complete";
				void this.load(id, true);
				break;
			case "answer_failed":
				a.status = "failed";
				a.failed = (e.reason as string) ?? "The answer failed.";
				void this.load(id, true).catch(() => {});
				break;
		}
		this.live = { ...this.live, [id]: a };
	}
}

export const TERMINAL = ["complete", "failed", "cancelled"];
export const answers = new Answers();
