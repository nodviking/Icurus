"""Spike S-1 and the WP-04 paraphrase check, run live against Groq.

  cd backend && .venv/bin/python eval/s1_intent.py            # S-1: 20 questions
  cd backend && .venv/bin/python eval/s1_intent.py --paraphrases  # 10 wordings of 20 seed questions

Needs GROQ_API_KEY in Icurus/.env. Writes the results table to docs/spikes/S-1.md (S-1) or
prints the agreement per seed (paraphrases). Never prints the key.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from icurus.llm.gateway import gateway
from icurus.understand.extract import understand

HERE = Path(__file__).parent
OUT = HERE.parent.parent / "docs" / "spikes" / "S-1.md"


async def one(q: str, state: dict | None = None) -> dict:
    t0 = time.monotonic()
    try:
        i = await understand(q, gateway(), datetime.now(UTC), thread_state=state)
        return {"ok": True, "s": round(time.monotonic() - t0, 2), "intent": i}
    except Exception as e:  # noqa: BLE001 - the spike records every failure
        return {"ok": False, "s": round(time.monotonic() - t0, 2), "error": f"{type(e).__name__}: {e}"}


def asks(i) -> list[tuple]:
    return sorted((a.operation, a.measurand, a.object) for a in i.asks)


async def s1() -> None:
    qs = json.loads((HERE / "questions.json").read_text())["s1"]
    rows, prev = [], None
    for q in qs:
        r = await one(q, prev if q.startswith("and ") else None)
        if r["ok"]:
            from icurus.understand.context import remember

            prev = remember(None, r["intent"], [], [])
        rows.append((q, r))
    ok = sum(r["ok"] for _, r in rows)
    lines = [f"Run {datetime.now(UTC):%Y-%m-%d %H:%M} UTC: {ok} of {len(rows)} parsed.", "", "| Question | Parsed | Seconds | Kind | Frames | Asks |", "|---|---|---|---|---|---|"]
    for q, r in rows:
        if r["ok"]:
            i = r["intent"]
            lines.append(f"| {q} | yes | {r['s']} | {i.kind} | {', '.join(t.frame for t in i.targets)} | {'; '.join(f'{a.operation} {a.measurand}' for a in i.asks)} |")
        else:
            lines.append(f"| {q} | no | {r['s']} | | | {r['error'][:80]} |")
    text = OUT.read_text() if OUT.exists() else ""
    OUT.write_text(text.split("## Results")[0] + "## Results\n\n" + "\n".join(lines) + "\n\nTokens per call are in the llm_calls table (purpose understand).\n")
    print("\n".join(lines))


async def paraphrases() -> None:
    para = json.loads((HERE / "questions.json").read_text())["paraphrases"]
    agree = 0
    for seed, variants in para.items():
        base = await one(seed)
        if not base["ok"]:
            print(f"seed failed: {seed}: {base['error']}")
            continue
        target = asks(base["intent"])
        same = 0
        for v in variants:
            r = await one(v)
            same += r["ok"] and asks(r["intent"]) == target
        agree += same
        print(f"{same:2d}/10 {seed}")
    print(f"total {agree} of {sum(len(v) for v in para.values())} paraphrases map to the same asks (R-04)")


if __name__ == "__main__":
    asyncio.run(paraphrases() if "--paraphrases" in sys.argv else s1())
