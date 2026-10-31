"""Generate the three Kaggle notebooks from the worker sources (single source of truth: workers/*/).

    python workers/build_notebooks.py        ->  workers/notebooks/0{1,2,3}_*_worker.ipynb

Each notebook embeds the exact worker code as %%writefile cells, so it runs on Kaggle without cloning the
ICURUS repository and every line it executes can be read in the notebook itself.
"""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).resolve().parent
SURYA_COMMIT = "78b827e4c9e01343210d4c896d6e915c0e03003e"
LUNARFM_COMMIT = "d54c67aad513cb9daca444afa425cfb278e4fbf8"

COMMON = ["__init__.py", "settings.py", "errors.py", "auth.py", "protocol.py", "gpu.py", "capabilities.py", "models.py",
          "io.py", "hub.py", "tasks.py", "selftest.py", "app.py", "serve.py", "client.py"]

WORKERS = {
    "terra": {
        "file": "01_terra_worker.ipynb",
        "title": "ICURUS worker Terra: Prithvi-EO-2.0 and the NASA-IBM Lunar Foundation Model",
        "package": "terra_worker", "modules": ["__init__.py", "raster.py", "prithvi.py", "lunarfm.py"],
        "gpu": "GPU T4 x2 (GPU 0: Prithvi heads, GPU 1: Lunar FM heads; one GPU also works)",
        "models": [
            ("model.prithvi.flood_segmentation", "implemented", "Prithvi-EO-2.0-300M-TL-Sen1Floods11 (published head)"),
            ("model.prithvi.burn_scar_segmentation", "implemented", "Prithvi-EO-2.0-300M-BurnScars (published head)"),
            ("model.lunarfm.crater_detection", "experimental", "Crater-Detection-NASA-IBM-Lunar-FM, NAC (published head)"),
            ("model.lunarfm.mare_patch_segmentation", "experimental", "IMP-Segmentation-NASA-IBM-Lunar-FM (published head)"),
            ("model.lunarfm.ice_prospectivity", "experimental", "Ice-Prospectivity-NASA-IBM-Lunar-FM (published head)"),
        ],
        "install": f'''import sys, subprocess
print("Python", sys.version.split()[0])
def pip(*a):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *a])
    if r.returncode: raise SystemExit(f"pip install {{a}} failed")
pip("fastapi>=0.115", "uvicorn>=0.30", "httpx>=0.27", "pydantic>=2.7", "pyngrok>=7.2", "huggingface_hub>=0.30")
# TerraTorch 1.2.x builds both the Prithvi heads (published for 0.99.8, checked to build on 1.2.13) and Lunar FM.
pip("terratorch>=1.2.6,<1.3", "rasterio>=1.4", "pystac-client>=0.8", "planetary-computer>=1.0", "shapely>=2", "pyproj>=3.6")
# Lunar FM package at the verified commit. --no-deps keeps Kaggle's NumPy/SciPy/torch (ICU-BE-003 11.6 step 2);
# its extra runtime deps are installed explicitly. --ignore-requires-python: the package declares <3.13.
pip("--no-deps", "--ignore-requires-python",
    "git+https://github.com/NASA-IMPACT/NASA-IBM-Lunar-Foundation-Model.git@{LUNARFM_COMMIT}")
pip("omegaconf>=2.3", "diffusers>=0.38,<0.39", "tokenizers>=0.22", "vector-quantize-pytorch>=1.29", "peft>=0.15",
    "hdf5plugin", "pyarrow", "segmentation-models-pytorch>=0.4,<0.6")
import importlib
for m in ("terratorch", "terratorch_integration", "rasterio", "pystac_client", "pyngrok"):
    importlib.import_module(m); print("ok", m)''',
        "demo": '''# A real flood/water map through the public tunnel: Sentinel-2 L2A over ~5 km of the Brahmaputra near Guwahati.
demo = {"task_id": f"demo-flood-{int(time.time())}", "capability": "model.prithvi.flood_segmentation",
        "inputs": [{"kind": "optical_image_stack",
                    "source": {"type": "stac", "catalog": "planetary-computer", "collection": "sentinel-2-l2a",
                               "items": [DEMO_S2_ITEM], "assets": ["B02", "B03", "B04", "B8A", "B11", "B12"]},
                    "aoi": DEMO_AOI}],
        "params": {"threshold": 0.5}, "deadline_s": 900}''',
        "demo_vars": '''# Find a real, low-cloud Sentinel-2 L2A scene over the demo box (the backend does this in production).
import planetary_computer, pystac_client
DEMO_AOI = {"type": "Polygon", "coordinates": [[[91.75, 26.10], [91.80, 26.10], [91.80, 26.15], [91.75, 26.15], [91.75, 26.10]]]}
cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1",
                                modifier=planetary_computer.sign_inplace)
items = list(cat.search(collections=["sentinel-2-l2a"], intersects=DEMO_AOI, datetime="2024-06-01/2024-10-31",
                        query={"eo:cloud_cover": {"lt": 20}}, max_items=20).items())
if not items:
    raise SystemExit("no low-cloud scene found; widen the dates")
best = min(items, key=lambda it: it.properties["eo:cloud_cover"])
DEMO_S2_ITEM = best.id
print("scene", DEMO_S2_ITEM, best.properties["datetime"], f"cloud {best.properties['eo:cloud_cover']:.1f}%")''',
    },
    "helios": {
        "file": "02_helios_worker.ipynb",
        "title": "ICURUS worker Helios: Surya-1.0 forecast and flare probability",
        "package": "helios_worker", "modules": ["__init__.py", "surya.py"],
        "gpu": "GPU T4 x2 (GPU 0: Surya forecast, GPU 1: flare head). 4096 px inputs: a GPU is required",
        "models": [
            ("model.surya.forecast_1h", "experimental", "Surya-1.0 (surya.366m.v1.pt), 1-12 h rollout, scored vs persistence"),
            ("model.surya.flare_probability", "experimental", "solar_flares_surya head: P(flare >= M1.0 in 24 h)"),
            ("model.surya.ar_segmentation", "planned", "head published, adapter not written"),
            ("model.surya.solar_wind", "planned", "head published, adapter not written"),
        ],
        "install": f'''import sys, subprocess, os
print("Python", sys.version.split()[0])
def pip(*a):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *a])
    if r.returncode: raise SystemExit(f"pip install {{a}} failed")
pip("fastapi>=0.115", "uvicorn>=0.30", "httpx>=0.27", "pydantic>=2.7", "pyngrok>=7.2", "huggingface_hub>=0.30")
SURYA = "/kaggle/working/Surya"
if not os.path.exists(SURYA):
    subprocess.run(["git", "clone", "-q", "https://github.com/NASA-IMPACT/Surya.git", SURYA], check=True)
subprocess.run(["git", "-C", SURYA, "checkout", "-q", "{SURYA_COMMIT}"], check=True)
# The repo's pyproject pins CUDA torch wheels; keep Kaggle's torch (--no-deps) and add the rest.
pip("--no-deps", "-e", SURYA)
pip("einops>=0.4", "timm>=0.9", "hdf5plugin>=3", "h5netcdf>=1.6", "numba>=0.56", "scikit-image>=0.19", "sunpy>=4",
    "peft>=0.4", "wandb>=0.15", "xarray", "pyyaml", "mpl-animators")
os.environ["SURYA_REPO"] = SURYA
os.environ.setdefault("WANDB_MODE", "disabled")
import importlib
for m in ("surya", "h5netcdf", "peft", "pyngrok"):
    importlib.import_module(m); print("ok", m)''',
        "demo": '''# Flare probability for the X-flare period of May 2024 (inside the archive, out-of-sample test split).
demo = {"task_id": f"demo-flare-{int(time.time())}", "capability": "model.surya.flare_probability",
        "inputs": [{"kind": "solar_image_cube", "source": {"type": "time", "time": "2024-05-10T06:00:00Z"}}],
        "deadline_s": 1200}''',
        "demo_vars": "",
    },
    "cosmos": {
        "file": "03_cosmos_worker.ipynb",
        "title": "ICURUS worker Cosmos: Zoobot 2.0, PhaseNet and EQTransformer",
        "package": "cosmos_worker", "modules": ["__init__.py", "zoobot_adapter.py", "seis_adapter.py"],
        "gpu": "GPU T4 x1 or x2 (GPU 0: Zoobot, GPU 1: SeisBench); every model also runs on CPU",
        "models": [
            ("model.phasenet.pick", "implemented", "SeisBench PhaseNet, weights stead/instance/scedc/... (update=True)"),
            ("model.eqtransformer.detect", "implemented", "SeisBench EQTransformer, detections + picks"),
            ("model.zoobot.embedding", "experimental", "mwalmsley/zoobot-encoder-convnext_nano (published encoder)"),
            ("model.zoobot.morphology", "implemented*", "*needs a trained tree head: run train_zoobot_tree.py (cell below)"),
        ],
        "install": '''import sys, subprocess
print("Python", sys.version.split()[0])
def pip(*a):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *a])
    if r.returncode: raise SystemExit(f"pip install {a} failed")
pip("fastapi>=0.115", "uvicorn>=0.30", "httpx>=0.27", "pydantic>=2.7", "pyngrok>=7.2", "huggingface_hub>=0.30")
pip("seisbench>=0.12,<0.13", "obspy>=1.4", "timm>=1.0")
# Zoobot pulls galaxy-datasets (the inference transform). --no-deps avoids reinstalling torch/NumPy; the
# runtime deps zoobot needs at import time are added explicitly.
pip("--no-deps", "zoobot==2.9.0", "galaxy-datasets==0.0.25")
pip("webdataset", "pytorch-lightning>=2", "astropy", "omegaconf", "wandb")
import importlib
for m in ("seisbench", "obspy", "timm", "zoobot", "galaxy_datasets", "pyngrok"):
    importlib.import_module(m); print("ok", m)''',
        "demo": '''# PhaseNet on one hour of EarthScope data from station IU.ANMO (Albuquerque).
demo = {"task_id": f"demo-picks-{int(time.time())}", "capability": "model.phasenet.pick",
        "inputs": [{"kind": "seismic_waveform_3c",
                    "source": {"type": "fdsn", "client": "EARTHSCOPE", "network": "IU", "station": "ANMO",
                               "location": "00", "channel": "BH?", "starttime": "2024-04-03T00:00:00",
                               "endtime": "2024-04-03T01:00:00"}}],
        "params": {"return_traces": False}, "deadline_s": 600}''',
        "demo_vars": "",
    },
}


def md(text: str):
    return nbf.v4.new_markdown_cell(text.strip())


def code(text: str):
    return nbf.v4.new_code_cell(text.strip())


def writefile(dest: str, src: Path):
    return code(f"%%writefile {dest}\n" + src.read_text())


def build(worker: str, spec: dict) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    table = "\n".join(f"| `{c}` | {s} | {n} |" for c, s, n in spec["models"])
    cells = [
        md(f"""
# {spec['title']}

Serves the ICURUS worker protocol (ICU-BE-003 Section 11) on port 8000 behind this account's static ngrok
domain. Only small JSON crosses the tunnel; imagery and waveforms are fetched here from public archives and
outputs go to the exchange bucket through pre-signed URLs.

| Capability | Status | Weights |
|---|---|---|
{table}

**Before running:** Settings → Accelerator: **{spec['gpu']}**; Settings → Internet: **on**;
Add-ons → Secrets: `ICURUS_WORKER_TOKEN`, `ICURUS_WORKER_SECRET`, `NGROK_AUTHTOKEN`, `NGROK_DOMAIN`
(and `HF_TOKEN`, optional, for faster Hugging Face downloads). Then **Run all**.

`MODEL_MODE=mock` (next cell) serves the same API without loading any model: every result is marked
`"mode": "mock"` and carries a MOCK warning, for testing the backend only.
"""),
        code(f'''import os
os.environ.setdefault("MODEL_MODE", "real")   # "mock" = API only, synthetic results, no models
WORKER = "{worker}"
RUN_SELF_TEST = True                          # real inference on small known inputs, results in /v1/health
os.environ.setdefault("ICURUS_WORKER_ROOT", "/kaggle/working")'''),
        md("## 1 · GPUs"),
        code('''import shutil, subprocess
if shutil.which("nvidia-smi"):
    print(subprocess.run(["nvidia-smi", "--query-gpu=index,name,memory.total,memory.used", "--format=csv"],
                         capture_output=True, text=True).stdout)
else:
    print("nvidia-smi not found: no GPU in this session (Settings -> Accelerator)")
import torch
print("torch", torch.__version__, "| CUDA", torch.cuda.is_available(), "| GPUs", torch.cuda.device_count())
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f"  cuda:{i} {p.name} {p.total_memory / 2**30:.1f} GiB, bf16={'yes' if p.major >= 8 else 'no (fp16 used)'}")'''),
        md("## 2 · Dependencies (pinned; Kaggle's NumPy, SciPy and torch are kept)"),
        code(spec["install"]),
        md("## 3 · Worker code\nThe shared runtime (`icurus_worker`) and this worker's adapters, written to `/kaggle/working/icurus`."),
        code('''import os, sys
os.makedirs("/kaggle/working/icurus/icurus_worker", exist_ok=True)
os.makedirs("/kaggle/working/icurus/''' + spec["package"] + '''", exist_ok=True)
if "/kaggle/working/icurus" not in sys.path:
    sys.path.insert(0, "/kaggle/working/icurus")'''),
    ]
    for f in COMMON:
        cells.append(writefile(f"/kaggle/working/icurus/icurus_worker/{f}", HERE / "common" / "icurus_worker" / f))
    for f in spec["modules"]:
        cells.append(writefile(f"/kaggle/working/icurus/{spec['package']}/{f}", HERE / worker / spec["package"] / f))
    if worker == "cosmos":
        cells.append(writefile("/kaggle/working/icurus/train_zoobot_tree.py", HERE / "cosmos" / "train_zoobot_tree.py"))
    cells += [
        md("## 4 · Secrets\nRead from Kaggle Secrets (or environment variables). Values are never printed."),
        code('''from icurus_worker.settings import secret
for name in ("ICURUS_WORKER_TOKEN", "ICURUS_WORKER_SECRET", "NGROK_AUTHTOKEN", "NGROK_DOMAIN", "HF_TOKEN"):
    v = secret(name)
    print(f"{name:22s} {'set (' + str(len(v)) + ' chars)' if v else 'MISSING' + (' (optional)' if name == 'HF_TOKEN' else '')}")'''),
        md("## 5 · Start the worker and the tunnel"),
        code(f'''import logging, importlib
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
from icurus_worker.serve import start
worker_pkg = importlib.import_module("{spec['package']}")
runtime = worker_pkg.build_runtime()
w = start(runtime, port=8000, log_level="warning")
print("local:", w.call("GET", "/v1/health").json()["state"])
url = w.open_tunnel()          # NGROK_DOMAIN secret = this account's static dev domain
print("PUBLIC URL:", url, "  <- set as ICURUS_WORKER_{worker.upper()}_URL on the backend")'''),
        code('''import json
caps = w.call("GET", "/v1/capabilities").json()
for c in caps["capabilities"]:
    print(f"{c['id']:42s} {c['status']:13s} runnable={str(c['runnable']):5s} {c['unavailable_reason'] or ''}")'''),
        md("## 6 · Self-test (real inference on small known inputs)\n"
           "Each capability runs once on a benchmark sample with a known answer; the verdicts appear in "
           "`/v1/health` → `self_test`. The first run downloads the weights (1 to 2 GB per model)."),
        code('''if RUN_SELF_TEST:
    st = w.self_test(timeout_s=5400)
    for cap, r in st["results"].items():
        verdict = "MOCK" if r.get("mode") == "mock" else {True: "PASS", False: "FAIL", None: "SKIP"}[r.get("passed")]
        print(f"{verdict:4s} {cap:42s} {r.get('message') or r.get('error') or ''}  ({r.get('seconds', '-')} s)")'''),
        md("## 7 · One task through the public tunnel\nExactly what the backend does: signed submit, poll, result."),
        *([code(spec["demo_vars"])] if spec["demo_vars"] else []),
        code("import time\n" + spec["demo"]),
        code('''r = w.call("POST", "/v1/tasks", demo, base=url).json()
print(r["status"], r.get("error"))
while r.get("status") in ("queued", "running"):
    time.sleep(5)
    r = w.call("GET", f"/v1/tasks/{demo['task_id']}", base=url).json()
    print(f"{r['status']:9s} {r['progress']:.0%} {r.get('message') or ''}")
print(json.dumps({k: r[k] for k in ("status", "mode", "model", "metrics", "warnings", "error", "timing")}, indent=1)[:4000])'''),
    ]
    if worker == "cosmos":
        cells += [
            md("## Optional · Train the Zoobot morphology head\nNo published Zoobot 2.0 checkpoint predicts Galaxy Zoo "
               "vote fractions, so `model.zoobot.morphology` stays unavailable until a head exists. This trains one on "
               "GZ DECaLS DR5 volunteer votes (several hours on a T4; downloads the image archive). Run it in a "
               "separate session, keep the checkpoint as a Kaggle dataset, and set `ZOOBOT_TREE_CHECKPOINT`."),
            code('''TRAIN_ZOOBOT_HEAD = False
if TRAIN_ZOOBOT_HEAD:
    !python /kaggle/working/icurus/train_zoobot_tree.py --root /kaggle/tmp/gz_decals_5 --max-galaxies 50000 \\
        --epochs 6 --out /kaggle/working/models/zoobot_tree_dr5.ckpt
# then: os.environ["ZOOBOT_TREE_CHECKPOINT"] = "/kaggle/working/models/zoobot_tree_dr5.ckpt" and re-run section 5'''),
        ]
    cells += [
        md("## 8 · Keep the session alive\nKaggle stops a session after 12 hours or when the weekly GPU quota runs "
           "out. This loop logs health every 10 minutes; stop it to shut the worker down cleanly."),
        code('''try:
    while True:
        h = w.call("GET", "/v1/health").json()
        print(time.strftime("%H:%M"), h["state"], "queue", h["queue_length"], "loaded",
              [m["id"] for m in h["loaded_models"]], [g["memory_free_mb"] for g in h["gpus"]])
        time.sleep(600)
except KeyboardInterrupt:
    w.stop()
    print("worker stopped")'''),
    ]
    nb["cells"] = cells
    nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                      "language_info": {"name": "python"},
                      "kaggle": {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True, "isGpuEnabled": True}}
    return nb


def main() -> None:
    out = HERE / "notebooks"
    out.mkdir(exist_ok=True)
    for worker, spec in WORKERS.items():
        nb = build(worker, spec)
        nbf.validate(nb)
        nbf.write(nb, out / spec["file"])
        print("wrote", out / spec["file"], len(nb["cells"]), "cells")


if __name__ == "__main__":
    main()
