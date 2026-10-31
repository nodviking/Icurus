"""Execute the three generated notebooks outside Kaggle in MODEL_MODE=mock (CI smoke test).

Kaggle paths are mapped to a temp dir; the install cell, the ngrok tunnel, the live STAC search and the
keep-alive loop are replaced (they need Kaggle/Internet). Everything else (writing the embedded code,
secrets, starting the worker, capabilities, self-test runner, a signed task round trip) runs as written.

    python workers/tests/run_notebooks_mock.py
"""

from __future__ import annotations

import copy
import os
import sys
import tempfile
from pathlib import Path

import nbformat
from nbclient import NotebookClient

HERE = Path(__file__).resolve().parents[1]


def prepare(nb, root: str):
    nb = copy.deepcopy(nb)
    keep = []
    for cell in nb.cells:
        src = cell.source
        if cell.cell_type == "code":
            if "def pip(" in src:
                src = "print('install skipped in CI')\nimport os\nos.environ.setdefault('SURYA_REPO', '" + \
                      os.environ.get("SURYA_REPO", "/kaggle/working/Surya") + "')"
            if "while True:" in src and "time.sleep(600)" in src:
                src = "w.stop(); print('stopped')"
            if "planetary_computer" in src and "DEMO_S2_ITEM" in src:
                src = ("DEMO_S2_ITEM = 'MOCK'\nDEMO_AOI = {'type': 'Polygon', 'coordinates': [[[91.75, 26.1], [91.8, 26.1], "
                       "[91.8, 26.15], [91.75, 26.1]]]}")
            src = src.replace("url = w.open_tunnel()", "url = f'http://127.0.0.1:{w.port}'")
            src = src.replace('os.environ.setdefault("MODEL_MODE", "real")', 'os.environ["MODEL_MODE"] = "mock"')
            src = src.replace("time.sleep(5)", "time.sleep(0.5)")
            src = src.replace("/kaggle/working", root)
        cell.source = src
        keep.append(cell)
    nb.cells = keep
    return nb


def main() -> int:
    failures = 0
    for i, name in enumerate(["01_terra_worker.ipynb", "02_helios_worker.ipynb", "03_cosmos_worker.ipynb"]):
        nb = nbformat.read(HERE / "notebooks" / name, as_version=4)
        with tempfile.TemporaryDirectory() as root:
            env_setup = nbformat.v4.new_code_cell(
                "import os\n"
                f"os.environ.update(ICURUS_WORKER_TOKEN='{'a' * 40}', ICURUS_WORKER_SECRET='{'b' * 64}', "
                "NGROK_AUTHTOKEN='unused', NGROK_DOMAIN='example.ngrok-free.app')\n"
                f"os.environ['ICURUS_WORKER_PORT'] = '{8790 + i}'")
            run = prepare(nb, root)
            run.cells.insert(0, env_setup)
            for c in run.cells:
                if c.cell_type == "code":
                    c.source = c.source.replace("port=8000", f"port={8790 + i}")
            client = NotebookClient(run, timeout=600, kernel_name="python3", resources={"metadata": {"path": root}})
            try:
                client.execute()
                outs = [o.get("text", "") for c in run.cells if c.cell_type == "code" for o in c.get("outputs", [])]
                text = "".join(outs)
                assert "PUBLIC URL:" in text and "mock" in text, text[-2000:]
                assert "FAIL" not in text, text[-3000:]
                print(f"OK   {name}: {sum(1 for c in run.cells if c.cell_type == 'code')} code cells executed")
                tail = [line for line in text.splitlines() if line.startswith(("PASS", "SKIP", "FAIL", "model.", "succeeded"))]
                print("     " + "\n     ".join(tail[:14]))
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {str(exc)[:3000]}")
    return failures


if __name__ == "__main__":
    sys.exit(main())
