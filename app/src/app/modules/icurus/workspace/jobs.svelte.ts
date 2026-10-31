/** Jobs of the open Project, fed by the Project event stream (ICU-VIS-001 §12). */
export interface Job {
	id: string;
	title: string;
	status: "queued" | "running" | "checking" | "done" | "failed" | "cancelled";
	progress: number;
	result_id: string | null;
	log?: Record<string, unknown>[];
	created_at?: string;
}

class Jobs {
	list = $state<Job[]>([]);
	popover = $state(false);
	readonly active = $derived(this.list.filter((j) => j.status === "queued" || j.status === "running" || j.status === "checking"));
	upsert(j: Job) {
		const i = this.list.findIndex((x) => x.id === j.id);
		if (i < 0) this.list = [j, ...this.list];
		else this.list[i] = j;
	}
	clear() {
		this.list = [];
	}
}

export const jobs = new Jobs();
