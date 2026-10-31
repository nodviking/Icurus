"""Startup self-test (ICU-BE-003 Section 11.6 step 5): one small, known input per capability, run through
the normal task path, judged against a known answer. Results are reported in /v1/health."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .protocol import TERMINAL, TaskRequest

log = logging.getLogger("icurus_worker.selftest")


async def run_self_test(runtime: Any, only: list[str] | None = None, timeout_s: float = 1800) -> dict[str, Any]:
    st = runtime.self_test
    st["state"] = "running"
    st["started_at"] = time.time()
    results: dict[str, Any] = st.setdefault("results", {})
    for cap in runtime.caps.values():
        if only and cap.id not in only:
            continue
        status, reason = cap.availability(runtime.settings.mock)
        if cap.selftest is None:
            results[cap.id] = {"passed": None, "message": "no self-test defined"}
            continue
        if status not in {"implemented", "experimental", "mock"}:
            results[cap.id] = {"passed": None, "skipped": True, "message": f"{status}: {reason}"}
            continue
        t0 = time.time()
        try:
            # mock mode never touches the network: the mock functions ignore inputs
            spec = {"request": {"inputs": []}, "judge": None} if runtime.settings.mock else cap.selftest()
        except Exception as exc:  # noqa: BLE001 - e.g. the benchmark tile could not be listed
            results[cap.id] = {"passed": False, "error": f"could not prepare the self-test input: {type(exc).__name__}: {exc}"}
            continue
        body = dict(spec["request"])
        body.setdefault("capability", cap.id)
        body["task_id"] = f"selftest-{cap.id.replace('.', '-')}-{int(time.time())}"[:64]
        body.setdefault("deadline_s", int(spec.get("deadline_s", 1200)))
        try:
            task, _ = runtime.tasks.submit(TaskRequest(**body))
            while task.status not in TERMINAL and time.time() - t0 < timeout_s:
                await asyncio.sleep(1.0)
            pub = task.public()
            if pub["status"] != "succeeded":
                results[cap.id] = {"passed": False, "status": pub["status"], "error": pub["error"],
                                   "seconds": round(time.time() - t0, 1)}
                continue
            if runtime.settings.mock:
                passed, message = True, "mock pipeline returned a well-formed result (no model was run)"
            else:
                passed, message = await asyncio.to_thread(
                    spec["judge"], pub, runtime.settings.work_dir / body["task_id"])
            results[cap.id] = {"passed": bool(passed), "message": message, "mode": pub["mode"],
                               "metrics": pub["metrics"][:8], "seconds": round(time.time() - t0, 1)}
        except Exception as exc:  # noqa: BLE001
            log.exception("self-test of %s crashed", cap.id)
            results[cap.id] = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
    st["state"] = "done"
    st["finished_at"] = time.time()
    return st
