"""What runs a task: a data connector, an algorithm, the land engine (WP-12) or a model worker
(WP-13). Outputs are JSON: data products carry their payload and licence; algorithm outputs are
their raw output.

WP-13: specialist model workers are reached through the ``WorkerClient`` from
``icurus_workers/common``.  Each worker pod (terra, helios, cosmos) exposes a predictable REST
interface; the backend submits a ``TaskRequest``, polls with back-off, and normalises the result
into the same dict shape the executor expects.

The ``WorkerClient`` is constructed once per process from environment variables:
    ICURUS_WORKER_TERRA_URL / _TOKEN / _SECRET
    ICURUS_WORKER_HELIOS_URL / _TOKEN / _SECRET
    ICURUS_WORKER_COSMOS_URL / _TOKEN / _SECRET
Unset workers are absent from the client; their capabilities report ``unavailable``.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from icurus.algorithms import ALGORITHMS, load_all
from icurus.capabilities.registry import Registry
from icurus.data.connectors import CONNECTORS
from icurus.engine.errors import EngineError
from icurus.planning.compiler import TaskSpec
from icurus.understand.timeparse import Interval

load_all()

log = logging.getLogger("icurus.runners")


def _interval(p: dict) -> Interval | None:
    if "interval" not in p:
        return None
    a, b = p["interval"]
    return Interval(datetime.fromisoformat(a), datetime.fromisoformat(b), f"{a} to {b}")


def payload(out: dict[str, Any]) -> dict[str, Any]:
    """The data an algorithm reads from an upstream output."""
    return out["data"] if "data" in out and "source" in out else out


# ---------------------------------------------------------------------------
# WP-13: worker client (singleton per process)
# ---------------------------------------------------------------------------

_worker_client = None


def _get_worker_client():
    """Return the process-level WorkerClient, initialising it on first call.

    The backend uses a shared token/secret for all worker pods (ICURUS_WORKER_TOKEN /
    ICURUS_WORKER_SECRET) with per-worker URLs (ICURUS_WORKER_{TERRA,HELIOS,COSMOS}_URL).
    This matches the documented .env.example pattern and the Settings class in config.py.

    WorkerClient.from_env() (from the workers package) expects per-worker TOKEN/SECRET vars;
    we build endpoints directly from settings so the shared-credential pattern works.
    """
    global _worker_client
    if _worker_client is None:
        try:
            from icurus_worker.client import WorkerClient, WorkerEndpoint  # type: ignore[import]

            from icurus.core.config import settings

            s = settings()
            token = s.worker_token
            secret = s.worker_secret
            eps = []
            for name, url in s.worker_urls().items():
                if url and token and secret:
                    eps.append(WorkerEndpoint(name, url, token, secret))
                elif url and not token:
                    log.warning(
                        "Worker %s has a URL set but ICURUS_WORKER_TOKEN is empty — "
                        "set ICURUS_WORKER_TOKEN and ICURUS_WORKER_SECRET to enable it.",
                        name,
                    )
            _worker_client = WorkerClient(eps)
        except ImportError:
            log.warning("icurus_worker package not found; model workers are unavailable")
            _worker_client = _NoWorkerClient()
    return _worker_client


class _NoWorkerClient:
    """Fallback when the icurus_worker package is not installed."""

    @property
    def endpoints(self) -> dict:
        return {}

    async def health(self, name: str, force: bool = False) -> None:
        return None

    async def run(self, name: str, task: dict[str, Any], on_update=None) -> dict[str, Any]:
        raise EngineError("worker_unavailable", f"icurus_worker package is not installed; {name} worker cannot be reached")


async def _run_on_worker(worker_name: str, t: TaskSpec, inputs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Submit a model-capability task to the named worker pod and return its output dict.

    Protocol (Section 7 / 11.2 of the spec):
    1. Health-check the worker; raise ``worker_unavailable`` if it is offline.
    2. Build a ``TaskRequest`` from the ``TaskSpec`` and its resolved inputs.
    3. Poll with back-off until the task reaches a terminal state.
    4. Map the worker's ``result`` dict back to the normalised output format
       that the executor and findings pipeline expect.

    Input resolution strategy
    -------------------------
    The executor passes ``inputs`` as resolved upstream outputs keyed by port
    name (``"in"``, ``"in2"``, …).  The worker protocol expects ``InputRef``
    objects whose ``source.type`` says how the data was obtained.  We convert
    each upstream output to an ``inline`` InputRef (safe for ≤256 kB payloads
    such as metadata, small arrays, and pre-signed S3 keys).  Large rasters
    are handled by the data-source connectors which already write to the object
    store; for those outputs the connector embeds an ``s3`` reference that the
    worker can fetch directly.
    """
    from icurus.core.ids import short_id

    client = _get_worker_client()

    # --- 1. health gate ---
    if worker_name not in client.endpoints:
        raise EngineError("worker_unavailable", f"Worker '{worker_name}' is not configured (set ICURUS_WORKER_{worker_name.upper()}_URL / _TOKEN / _SECRET).")

    health = await client.health(worker_name)
    if health is None:
        raise EngineError("worker_unavailable", f"Worker '{worker_name}' is offline or unreachable. Check the ngrok tunnel and worker process.")
    # Worker protocol uses "state" (not "status"); "ready" and "degraded" both allow inference
    # ("degraded" means one self-test failed but runnable capabilities are still available).
    worker_state = health.get("state") or health.get("status")
    if worker_state not in ("ready", "degraded", "ok", "loaded"):
        raise EngineError("worker_busy", f"Worker '{worker_name}' is not ready (state: {worker_state}). Try again shortly.")

    # --- 2. build TaskRequest ---
    task_id = short_id("wt_", 8)

    # Convert upstream outputs to inline InputRefs
    input_refs: list[dict[str, Any]] = []
    for port_name, upstream_output in inputs.items():
        # If the upstream already has an s3/stac reference, pass it through
        if isinstance(upstream_output, dict) and upstream_output.get("_ref_type") in ("s3", "stac", "url", "hf", "fdsn"):
            ref_type = upstream_output["_ref_type"]
            source = {"type": ref_type, **{k: v for k, v in upstream_output.items() if k != "_ref_type"}}
            input_refs.append({"kind": upstream_output.get("kind", "unknown"), "source": source, "name": port_name})
        else:
            # Inline: safe for small payloads
            input_refs.append({"kind": upstream_output.get("kind", "unknown") if isinstance(upstream_output, dict) else "inline", "source": {"type": "inline", "data": upstream_output}, "name": port_name})

    # upload URLs into the exchange bucket, only while its limits have room (exchange.py)
    from icurus.execution import exchange

    upload_note: str | None = None
    try:
        outputs, why = await exchange.issue(worker_name, task_id, t.capability, t.params)
        if why:
            upload_note = f"Model outputs were not uploaded because {why}; they stay on the worker until the task expires."
    except Exception:
        log.warning("could not issue exchange upload URLs for %s", task_id, exc_info=True)
        outputs = []

    task_request = {
        "task_id": task_id,
        "capability": t.capability,
        "capability_version": t.version,
        "inputs": input_refs,
        "params": t.params,
        "outputs": outputs,
        "deadline_s": 600,
    }

    async def settle(artifacts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        if not outputs:
            return artifacts, []
        try:
            return await exchange.settle(task_id, artifacts)
        except Exception:
            log.warning("could not measure exchange uploads for %s", task_id, exc_info=True)
            return artifacts, []

    # --- 3. submit and poll ---
    log.info("submitting task %s (%s) to worker %s", task_id, t.capability, worker_name)
    try:
        state = await client.run(worker_name, task_request)
    except Exception as exc:
        await settle([])
        # WorkerCallError or network failures
        code = getattr(exc, "error", {}).get("code", "worker_error") if hasattr(exc, "error") else "worker_error"
        msg = str(exc)
        # Map known error codes to EngineError codes
        _code_map = {
            "deadline_exceeded": "deadline_exceeded",
            "model_not_loaded": "worker_unavailable",
            "gpu_oom": "worker_busy",
            "invalid_input": "invalid_input",
            "unsupported_capability": "capability_not_wired",
        }
        raise EngineError(_code_map.get(code, "worker_error"), f"Worker '{worker_name}' returned error for {t.capability}: {msg}") from exc

    # --- 4. normalise output ---
    artifacts, upload_warnings = await settle(state.get("artifacts") or [])
    state["artifacts"] = artifacts
    state["warnings"] = [*(state.get("warnings") or []), *upload_warnings, *([upload_note] if upload_note else [])]
    if state["status"] == "failed":
        err = (state.get("error") or {})
        raise EngineError(err.get("code", "worker_error"), err.get("message", f"Worker task {task_id} failed on '{worker_name}'"))
    if state["status"] == "cancelled":
        raise EngineError("cancelled", f"Worker task {task_id} was cancelled on '{worker_name}'")

    # Worker protocol (TaskRecord.public()): fields are at the top level of state
    result: dict[str, Any] = {
        "metrics": state.get("metrics", []),
        "artifacts": state.get("artifacts", []),
        "raw": state.get("raw", {}),
        "input_stats": state.get("input_stats", {}),
        "timing": state.get("timing", {}),
        "warnings": state.get("warnings", []),
        "model": state.get("model"),
        "mode": state.get("mode", "real"),
    }
    # Also forward any metrics directly into top-level for findings/algorithms
    for m in result["metrics"]:
        if isinstance(m, dict) and "name" in m and "value" in m:
            result[m["name"]] = m["value"]

    # Attach worker provenance so findings can reference it
    result["_worker"] = worker_name
    result["_task_id"] = task_id
    result["_capability"] = t.capability
    return result


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------


class Runners:
    def __init__(self, registry: Registry, extra: dict[str, Any] | None = None) -> None:
        self.registry = registry
        self.extra = extra or {}  # capability id -> async callable(task, inputs) for WP-12 and WP-13

    async def __call__(self, t: TaskSpec, inputs: dict[str, dict[str, Any]]) -> dict[str, Any]:
        if t.capability in self.extra:
            return await self.extra[t.capability](t, inputs)
        if t.capability in CONNECTORS:
            p = {k: v for k, v in t.params.items() if k not in ("target", "interval")}
            prod = await CONNECTORS[t.capability].get(t.params.get("target"), _interval(t.params), p)
            return {"source": prod.source, "kind": prod.kind, "data": prod.data, "licence": prod.licence, "attribution": prod.attribution, "fetched_at": prod.fetched_at, "warnings": prod.warnings, "cache_key": prod.cache_key}
        if t.capability in ALGORITHMS:
            ordered = [payload(inputs[k]) for k in sorted(inputs, key=lambda n: (n != "in", n))]
            # the auxiliary inputs come after the main one: baseline, record
            return await asyncio.to_thread(ALGORITHMS[t.capability], ordered, t.params)
        cap = self.registry.by_id(t.capability)
        # WP-13: model capabilities routed to the correct worker pod
        if cap and cap.kind == "model" and cap.host and cap.host.worker in ("terra", "helios", "cosmos"):
            worker_name = cap.host.worker
            log.info("routing model capability %s to worker %s", t.capability, worker_name)
            return await _run_on_worker(worker_name, t, inputs)
        what = "a specialist model worker" if cap and cap.kind == "model" else "the land engine adapter" if t.capability.startswith("algo.land.") else "a runner"
        raise EngineError("capability_not_wired", f"{t.capability} needs {what}, which this deployment does not run yet.")
