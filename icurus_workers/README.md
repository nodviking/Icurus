# ICURUS model workers (Terra, Helios, Cosmos)

Three Kaggle GPU notebooks that serve the five specialist models of ICU-BE-003 (Section 11) through one
asynchronous, authenticated HTTP protocol behind static ngrok domains.

| Notebook | Worker | Models | GPU plan |
|---|---|---|---|
| `notebooks/01_terra_worker.ipynb` | Terra | Prithvi-EO-2.0-300M flood (TL, Sen1Floods11) and burn-scar heads; NASA-IBM Lunar FM crater, IMP and ice heads | GPU 0 Prithvi, GPU 1 Lunar FM |
| `notebooks/02_helios_worker.ipynb` | Helios | Surya-1.0 forecast (1 to 12 h), Surya flare head (≥ M1.0 in 24 h) | GPU 0 forecast, GPU 1 flare head |
| `notebooks/03_cosmos_worker.ipynb` | Cosmos | Zoobot 2.0 (embedding; morphology with a trained head), SeisBench PhaseNet and EQTransformer | GPU 0 Zoobot, GPU 1 SeisBench, CPU fallback |

```
workers/
  common/icurus_worker/   protocol runtime (FastAPI app, auth, tasks, model registry, I/O, tunnel) + backend client
  terra/terra_worker/     prithvi.py, lunarfm.py, raster.py
  helios/helios_worker/   surya.py
  cosmos/cosmos_worker/   zoobot_adapter.py, seis_adapter.py;  cosmos/train_zoobot_tree.py
  notebooks/              generated: python workers/build_notebooks.py (do not edit by hand)
  */tests/                protocol, integration and plumbing tests;  tests/run_notebooks_mock.py
```

The `.py` files are the source of truth. `build_notebooks.py` copies them into the notebooks as `%%writefile`
cells, so each notebook runs on Kaggle without cloning this repository. After changing a source file, rebuild.

## What works, and what still needs weights, data or training

Status as served in `/v1/capabilities`. "Verified here" means the code path ran in this repository's tests;
the real-weight self-tests run only on Kaggle, because the build environment could not reach Hugging Face,
the AWS buckets, FDSN or the SeisBench weight servers (see [Testing](#testing)).

| Capability | Status | Weights | Needs before it answers users |
|---|---|---|---|
| `model.prithvi.flood_segmentation` | implemented | published head `Prithvi-EO-V2-300M-TL-Sen1Floods11.pt` | nothing; the self-test runs the repo's example chip |
| `model.prithvi.burn_scar_segmentation` | implemented | published head `Prithvi_EO_V2_300M_BurnScars.pt` | nothing; trained on US HLS chips only |
| `model.prithvi.land_cover` | planned | none | fine-tuning (not in this build) |
| `model.lunarfm.crater_detection` | experimental | published `Crater-Detection-NASA-IBM-Lunar-Foundation-Model` (NAC) | nothing. The spec listed it as "planned (fine-tune)", but NASA has since published the head. WAC head published, not wired |
| `model.lunarfm.mare_patch_segmentation` | experimental | published `IMP-Segmentation-NASA-IBM-Lunar-Foundation-Model` | nothing (head-only checkpoint completed from `backbone/checkpoint.pt`, checked key by key) |
| `model.lunarfm.ice_prospectivity` | experimental | published `Ice-Prospectivity-NASA-IBM-Lunar-Foundation-Model` | nothing; output is a prospectivity model, not measured ice |
| `model.surya.forecast_1h` | experimental | `surya.366m.v1.pt` | **T4 memory at 4096 px is unverified** (spec risk S-2); first Kaggle self-test answers it |
| `model.surya.flare_probability` | experimental | NASA `solar_flare_weights.pth` (Apache-2.0) | the only published head predicts **≥ M1.0 within 24 h**. C/M/X heads (DMLAB-GSU, GPL-3.0) use another codebase: not integrated |
| `model.surya.ar_segmentation`, `model.surya.solar_wind` | planned | heads published | adapters not written |
| `model.phasenet.pick` | implemented | SeisBench `stead` (default), `instance` (IV, MN), `scedc` (CI, AZ), any other by `weights` | nothing |
| `model.eqtransformer.detect` | implemented | SeisBench `original` (default) or any other | nothing |
| `model.zoobot.embedding` | experimental | published encoder `mwalmsley/zoobot-encoder-convnext_nano` | nothing; a representation, not an answer |
| `model.zoobot.morphology` | implemented, **unavailable until a head exists** | **no published Zoobot 2.0 vote-fraction head** | train one: `cosmos/train_zoobot_tree.py` (GZ DECaLS DR5 votes, a few hours on a T4), set `ZOOBOT_TREE_CHECKPOINT`. Catalogued galaxies are answered from the GZ DESI catalogue on the backend |

A capability that cannot run says why (`runnable: false`, `unavailable_reason`), and a submit to it returns
`409 capability_unavailable`. No worker produces a value without running its model.

## Set up a worker (once per team member)

Each worker runs on a different Kaggle account with that person's own ngrok account (Section 11.1).

1. **ngrok:** sign up, copy the authtoken, and note the account's free static domain
   (Dashboard → Domains, e.g. `blue-otter-123.ngrok-free.app`).
2. **Keys:** on any machine with this repo, run `python -m icurus_worker.keys terra` (from `workers/common`).
   It prints a token and a signing secret for the notebook, and the matching lines for the backend `.env`.
3. **Kaggle:** create a notebook from `notebooks/0X_<worker>_worker.ipynb` (File → Import Notebook).
   - Settings → Accelerator: **GPU T4 ×2**. Settings → Internet: **On**.
   - Add-ons → Secrets → add and attach to the notebook:

     | Secret | Value |
     |---|---|
     | `ICURUS_WORKER_TOKEN` | token from step 2 (≥ 24 chars) |
     | `ICURUS_WORKER_SECRET` | signing secret from step 2 (≥ 32 chars) |
     | `NGROK_AUTHTOKEN` | ngrok authtoken |
     | `NGROK_DOMAIN` | the static domain, without `https://` |
     | `HF_TOKEN` (optional) | Hugging Face read token: faster, less rate-limited downloads |

4. **Run all.** The notebook installs pinned dependencies (keeping Kaggle's NumPy, SciPy and torch), writes
   the worker code, checks the secrets (presence only, never values), starts uvicorn on port 8000, opens the
   tunnel, and prints `PUBLIC URL: https://…`. It then runs the self-test: each capability once on a small
   known input with a known answer. On first start this downloads 1 to 2 GB of weights per model into
   `/kaggle/working/models`. Section 7 sends one real task through the public URL.
5. Leave section 8 (keep-alive) running during demos. Kaggle stops sessions at 12 h or when the weekly GPU
   quota ends. Restarting is "Run all" again: the static domain stays the same, so the backend needs no change.

**Mock mode.** Set `MODEL_MODE=mock` in the first cell to serve the same API with no models loaded. Every
result then carries `"mode": "mock"`, a model id starting with `mock:` and the warning `MOCK RESULT: …`.
The backend must never present such results to users. Use mock mode for backend integration tests only.

## Protocol

All six endpoints need `Authorization: Bearer <token>` plus an HMAC signature, and nothing outside `/v1`
is served (no docs, no file browser).

```
X-ICURUS-Timestamp: <unix seconds>                         rejected if more than 60 s from the worker clock
X-ICURUS-Signature: hex(HMAC_SHA256(secret, METHOD \n PATH[?QUERY] \n TIMESTAMP \n hex(SHA256(body))))
Content-Type: application/json        ngrok-skip-browser-warning: 1
```

| Method | Path | Returns |
|---|---|---|
| GET | `/v1/health` | `state` (ready, busy, degraded), loaded models, GPU memory, queue length, self-test verdicts, version |
| GET | `/v1/capabilities` | registry descriptors (Section 8.2) plus live `status`, `runnable`, `unavailable_reason`, `mode` |
| POST | `/v1/tasks` | 202 and the task (200 when the same `task_id` and body are re-submitted; 409 if the body differs) |
| GET | `/v1/tasks/{id}` | `status` queued, running, succeeded, failed or cancelled; `progress`, `metrics`, `artifacts`, `raw`, `input_stats`, `timing`, `warnings`, `error` |
| POST | `/v1/tasks/{id}/cancel` | queued tasks stop at once; running tasks stop at the next step (`cancel_requested`) |
| POST | `/v1/models/{id}/unload` | frees GPU memory (409 if a running task uses the model) |

Errors always use `{"error": {"code", "message", "detail"}}`. The codes are `unauthorized`, `bad_signature`,
`stale_request`, `not_found`, `unknown_capability`, `capability_unavailable`, `conflict`, `invalid_input`,
`input_unavailable`, `model_not_loaded`, `out_of_memory`, `deadline_exceeded` and `internal`. Models load
on first use, with one task per GPU at a time, and unload after 15 idle minutes (`ICURUS_IDLE_UNLOAD_S`).

**Inputs travel by reference** (`source.type`): `stac`, `url`, `s3` (public, unsigned), `hf`, `fdsn`, `time`
(Surya Bench archive), `sky` (Legacy Surveys cutout), `example` (ObsPy's bundled event) or `inline` (under 256 kB).
**Outputs** go to the pre-signed PUT URLs in `outputs[]` (name, put_url, key, content_type). Artifacts without
a URL stay on the worker disk, marked `uploaded: false`, with a `local:` key.

Example requests:

```jsonc
// Terra: flood map (backend picks the Sentinel-2 L2A items over the AOI; worker reads B02..B12 itself)
{"task_id": "tk_91a2", "capability": "model.prithvi.flood_segmentation", "deadline_s": 900,
 "inputs": [{"kind": "optical_image_stack",
             "source": {"type": "stac", "catalog": "planetary-computer", "collection": "sentinel-2-l2a",
                        "items": ["<item id>"], "assets": ["B02","B03","B04","B8A","B11","B12"]},
             "aoi": {"type": "Polygon", "coordinates": [[[91.75,26.10],[91.80,26.10],[91.80,26.15],[91.75,26.15],[91.75,26.10]]]}}],
 "params": {"threshold": 0.5, "overlap": 64, "mask_clouds": true},
 "outputs": [{"name": "mask", "put_url": "https://…", "key": "exchange/tk_91a2/mask.tif", "content_type": "image/tiff"},
             {"name": "probability", "put_url": "https://…", "key": "exchange/tk_91a2/probability.tif", "content_type": "image/tiff"}]}
// -> metrics water_area (km2, true pixel areas), water_area_at_p0.4 / p0.6, valid_area, valid_fraction, cloud_fraction

// Terra: lunar craters on an 8-bit NAC tile (any size; tiled at 256 px, merged with NMS)
{"task_id": "tk_c1", "capability": "model.lunarfm.crater_detection",
 "inputs": [{"kind": "lunar_tile_bundle", "source": {"type": "s3", "bucket": "nasa-lunar-fm-bench", "key": "<tile>.tif"}}],
 "params": {"pixel_scale_m": 1.0, "score_threshold": 0.5}}

// Terra: ice prospectivity for a SOMBench polar tile (all eight layers fetched by prefix)
{"task_id": "tk_i1", "capability": "model.lunarfm.ice_prospectivity",
 "inputs": [{"kind": "lunar_tile_bundle", "source": {"type": "hf", "prefix": "patch_0000_0001_80N"}}]}

// Helios: 3-hour forecast from 2014-01-07 16:00 UTC, scored against observed SDO and persistence
{"task_id": "tk_s1", "capability": "model.surya.forecast_1h", "deadline_s": 1800,
 "inputs": [{"kind": "solar_image_cube", "source": {"type": "time", "time": "2014-01-07T16:00:00Z"}}],
 "params": {"rollout_steps": 2, "channels_out": ["aia171", "aia193"], "preview_size": 1024}}

// Helios: P(flare >= M1.0 within 24 h), with the observed GOES class returned beside it
{"task_id": "tk_f1", "capability": "model.surya.flare_probability",
 "inputs": [{"kind": "solar_image_cube", "source": {"type": "time", "time": "2024-05-10T06:00:00Z"}}]}

// Cosmos: picks at one station for one hour
{"task_id": "tk_p1", "capability": "model.phasenet.pick",
 "inputs": [{"kind": "seismic_waveform_3c", "source": {"type": "fdsn", "client": "EARTHSCOPE", "network": "IU",
             "station": "ANMO", "location": "00", "channel": "BH?",
             "starttime": "2024-04-03T00:00:00", "endtime": "2024-04-03T01:00:00"}}],
 "params": {"P_threshold": 0.3, "S_threshold": 0.3}}

// Cosmos: Zoobot on a Legacy Surveys cutout
{"task_id": "tk_z1", "capability": "model.zoobot.embedding",
 "inputs": [{"kind": "galaxy_cutout", "source": {"type": "sky", "ra": 202.4696, "dec": 47.1952,
             "layer": "ls-dr9", "pixscale": 2.0, "size": 424}}]}
```

Each result carries the raw contract of Table 27: model id, weights file, Hugging Face revision and sha256;
units on every metric; `input_stats` for the validity checks (band statistics and z-scores against the
training data, cloud fraction, noise per trace, cutout scale, archive files); and limitation warnings
(optical flood maps fail under cloud; picks are not locations; Surya is not an official warning; lunar
outputs are candidates; ice prospectivity is not measured ice).

## Connect to ICURUS

1. Add the three workers to the backend `.env` (lines printed by `python -m icurus_worker.keys <name>`):
   ```
   ICURUS_WORKER_TERRA_URL=https://<terra-static-domain>
   ICURUS_WORKER_TERRA_TOKEN=…
   ICURUS_WORKER_TERRA_SECRET=…
   # same for HELIOS and COSMOS
   ```
2. Install the client into the backend environment: `cd backend && uv pip install -e ../workers/common`.
3. Use it from the planned `icurus.workers` package (Section 7.1). It follows the spec's tunnel budget:
   health checked on demand and cached 5 min, a worker is offline after two failures and rechecked after
   10 min, polling at 2, 4, 8 and then every 10 s, and a warning at 70% of the 20,000 requests a month.
   ```python
   from icurus_worker.client import WorkerClient
   workers = WorkerClient.from_env()
   if await workers.health("terra"):                       # None = offline -> degrade (Section 11.7)
       result = await workers.run("terra", task)           # submit + poll until done or deadline
   ```
4. Issue a pre-signed PUT URL per output (exchange bucket reachable from Kaggle, e.g. Cloudflare R2,
   30 min expiry), then copy finished artifacts into MinIO.
5. Turn the existing stub `T-21 Segment (model)` in `engine/tools/builtin.py` into a call to
   `model.prithvi.*` when Terra's health is ready, and register every `/v1/capabilities` descriptor in the
   capability registry. Their `status` and `runnable` fields feed the hard filters of Section 8.6.

## Testing

```sh
cd workers && pip install -e common[dev] && pip install terratorch seisbench obspy timm zoobot galaxy-datasets
git clone https://github.com/NASA-IMPACT/Surya ../ext/Surya
git clone https://github.com/NASA-IMPACT/NASA-IBM-Lunar-Foundation-Model ../ext/lunarfm
SURYA_REPO=../ext/Surya PYTHONPATH=../ext/lunarfm:common pytest common/tests terra/tests helios/tests cosmos/tests
SURYA_REPO=../ext/Surya PYTHONPATH=../ext/lunarfm python tests/run_notebooks_mock.py
```

These tests ran in the build environment (31 test cases, plus all three notebooks executed in mock mode),
which had no GPU and could not reach any weight or data host:

- **Protocol** (11): token, signature, stale timestamps, tampered bodies, only `/v1` served, idempotent
  re-submit and conflicts, async lifecycle, failure reporting, cancelling queued and running tasks,
  deadlines, unload, unavailable capabilities, labelled mock mode, refusal to start without secrets.
- **Integration** (4): a real uvicorn thread with the backend `WorkerClient` (signing, polling), upload to a
  pre-signed PUT URL with sha256 check, and every capability of every worker in mock mode, self-tests included.
- **Plumbing with random weights** (16). These check wiring and maths, not model skill.
  - Prithvi: the published Sen1Floods11 config builds under TerraTorch 1.2.13 (319 M parameters), and the
    official normalisation and `forward(x, temporal_coords, location_coords)` run through the API on a UTM
    GeoTIFF, with true-area accounting checked against hand calculation and COG outputs written.
  - Lunar FM: tiling, offsets and NMS, the dict input for multimodal layers, and normalisation (stub
    networks; the real Lunar backbone config is only on Hugging Face).
  - Surya: the official easy-inference path on a tiny HelioSpectFormer with synthetic frames: a 3-step
    rollout, scoring against observed frames and persistence, and an unobserved hour left unscored.
  - Surya flare: the batch has shape (1, 13, 2, H, W), the GOES label join works, and the repo's flare module
    imports.
  - SeisBench: `annotate` and `classify_aggregate` on ObsPy's bundled event, short-trace padding, station
    rejection, Z/N/E renaming.
  - Zoobot: Zoobot's own inference transform, Dirichlet-to-vote-fraction maths with the "asked" chain on the
    DR5 schema, the tree and embedding paths, and blank-cutout detection.

**Not tested here: inference with the real weights.** Each notebook's self-test does that on Kaggle against
known answers, and reports the verdicts in `/v1/health`:

| Capability | Self-test input | Pass condition |
|---|---|---|
| Prithvi flood, burn | the example chip in each model repo | some but not all pixels positive |
| Lunar craters | SOMBench NAC test tile (from the official notebook) | recall ≥ 30% at IoU 0.5 against the labels |
| Lunar IMP | first SOMBench IMP test tile | IoU ≥ 0.30 against the mask (card: 0.57) |
| Lunar ice | SOMBench ice tile with the most structure | RMSE ≤ 0.10 against the label (card: 0.029) |
| Surya forecast | 2014-01-07 16:00 UTC | finite, median RMSE/persistence < 1.5 (value reported) |
| Surya flare | 2024-05-10 06:00 UTC (AR 13664, X-flares; out-of-sample test split) | P ≥ 0.5 |
| PhaseNet, EQTransformer | ObsPy example BW.RJOB (local event) | a P pick; EQT also a detection |
| Zoobot | M51 (ls-dr9, 2″/px) | encoder: finite vector; morphology: featured-or-disk > 0.5 |

## Known risks and open points

- **Surya on a T4.** Whether 4096 px inference fits 16 GB is unmeasured. The result reports `gpu_peak_memory`,
  and out-of-memory failures return `out_of_memory`. If it does not fit, the fallback the spec allows
  (reduced resolution) is not implemented: Surya has no supported path for it.
- **Inputs:**
  - The flood head was trained on Sentinel-2 L1C, but Planetary Computer serves L2A. The worker removes
    the L2A offset from processing baseline 04.00 and adds a warning about the domain shift.
  - GZ DESI used cutout scales that depend on galaxy size. Pass `pixscale` when the radius is known.
- **Versions:**
  - TerraTorch: Prithvi's repo pins 0.99.8, but the heads were checked to build on 1.2.13, which Lunar FM requires.
  - The Lunar FM package declares Python < 3.13; the notebook installs it with `--ignore-requires-python`.
- **Licences:** SeisBench, Zoobot and the GSU flare heads are GPL-3.0. They run as separate services, and no
  GPL code is linked into the backend (Section 23.3).
