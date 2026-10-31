import { api, ApiError } from "../api/client";
import type { Project } from "../api/types";

/** The open Project. One per window; reloaded when the route's id changes. */
class OpenProject {
	id = $state<string | null>(null);
	project = $state<Project | null>(null);
	error = $state<ApiError | null>(null);

	async open(id: string) {
		if (this.id === id && (this.project || this.error)) return;
		this.id = id;
		this.project = null;
		this.error = null;
		try {
			const p = await api.get<Project>(`/projects/${encodeURIComponent(id)}`);
			if (this.id === id) this.project = p;
		} catch (e) {
			if (this.id === id) this.error = e instanceof ApiError ? e : new ApiError(0, "unknown", String(e));
		}
	}

	async reload() {
		if (!this.id) return;
		const id = this.id;
		const p = await api.get<Project>(`/projects/${encodeURIComponent(id)}`).catch(() => null);
		if (p && this.id === id) this.project = p;
	}

	get role() {
		return this.project?.role ?? null;
	}
	get canEdit() {
		return this.role === "owner" || this.role === "editor";
	}
}

export const current = new OpenProject();
