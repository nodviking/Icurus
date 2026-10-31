import { api } from "../api/client";
import type { ProjectSummary } from "../api/types";

/** The signed-in user's Projects, for the sidebar. Loaded once and refreshed when a Project opens. */
class Projects {
	list = $state<ProjectSummary[] | null>(null);
	private loading: Promise<void> | null = null;

	load() {
		this.loading ??= api
			.get<ProjectSummary[]>("/projects")
			.then((l) => void (this.list = [...l].sort((a, b) => b.last_activity.localeCompare(a.last_activity))))
			.catch(() => void (this.list ??= []))
			.finally(() => (this.loading = null));
		return this.loading;
	}
}

export const projects = new Projects();
