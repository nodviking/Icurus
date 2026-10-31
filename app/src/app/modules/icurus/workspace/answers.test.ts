import { describe, expect, it, vi } from "vitest";
import { answers } from "./answers.svelte";
import { data, type ProjectEvent } from "./data.svelte";

vi.mock("../api/client", () => ({ api: { get: vi.fn(() => Promise.reject(new Error("offline"))) }, blobUrl: vi.fn(), download: vi.fn() }));

const send = (e: ProjectEvent) => {
	for (const l of data.listeners) l(e);
};

describe("answers store (ICU-BE-003 UI-18, Table 18 events)", () => {
	it("builds a running answer from its events", () => {
		answers.reset("p1");
		send({ type: "intent_ready", answer_id: "a1", summary: { kind: "analytical", asks: ["measure kp"], targets: [] }, assumptions: ["Last 24 hours"] });
		expect(answers.live.a1.status).toBe("planning");
		send({ type: "plan_ready", answer_id: "a1", plan: {}, reasons: { "0": "highest score" }, time_s: 4 });
		send({ type: "task_started", answer_id: "a1", task_id: "t1", title: "Kp index", host: "backend" });
		send({ type: "task_started", answer_id: "a1", task_id: "t2", title: "Flood map", host: "terra" });
		send({ type: "task_finished", answer_id: "a1", task_id: "t1", cached: true });
		send({ type: "task_failed", answer_id: "a1", task_id: "t2", message: "Terra is offline" });
		const a = answers.live.a1;
		expect(a.status).toBe("running");
		expect(a.tasks.map((t) => [t.id, t.state, t.host])).toEqual([["t1", "done", "backend"], ["t2", "failed", "terra"]].sort());
		expect(a.tasks.find((t) => t.id === "t1")?.cached).toBe(true);
		send({ type: "finding_ready", answer_id: "a1", finding_id: "f_1", headline: "Kp 9" });
		send({ type: "answer_delta", answer_id: "a1", section: "summary", text: "Kp reached 9.00. " });
		send({ type: "answer_delta", answer_id: "a1", section: "summary", text: "A severe storm." });
		expect(answers.live.a1.status).toBe("composing");
		expect(answers.live.a1.text.summary).toBe("Kp reached 9.00. A severe storm.");
		send({ type: "answer_failed", answer_id: "a1", reason: "Stopped" });
		expect(answers.live.a1.failed).toBe("Stopped");
	});
	it("tracks worker states and ignores other events", () => {
		send({ type: "worker_state", worker_id: "terra", state: "degraded" });
		send({ type: "job_started", job: "j1" });
		expect(answers.workers.terra).toBe("degraded");
		expect(Object.keys(answers.live)).toEqual(["a1"]);
	});
});
