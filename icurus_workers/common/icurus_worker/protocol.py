"""Wire models of the worker protocol (ICU-BE-003 Section 11.2)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TaskStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
TERMINAL: frozenset[str] = frozenset({"succeeded", "failed", "cancelled"})


class InputRef(BaseModel):
    """An input passed by reference. ``source.type`` says how the worker fetches it:

    stac   {"catalog": "planetary-computer"|<url>, "collection"?, "items": [...], "assets": [...]}
    url    {"url": "https://...", "format"?: "tif"|"png"|"jpg"|"npy"|"mseed"|"nc"}
    s3     {"bucket": "...", "key": "...", "region"?: "us-west-2"}   (public buckets, unsigned)
    hf     {"repo": "...", "file": "...", "repo_type"?: "dataset"|"model", "revision"?}
    fdsn   {"client": "EARTHSCOPE", "network", "station", "location", "channel", "starttime", "endtime"}
    time   {"time": "2014-01-07T16:00:00Z"}            (archive lookup, e.g. Surya Bench)
    sky    {"ra": deg, "dec": deg, "layer"?, "pixscale"?, "size"?}   (Legacy Survey cutout)
    inline {"data": <JSON, under 256 kB>}
    """

    model_config = ConfigDict(extra="allow")

    kind: str
    source: dict[str, Any]
    aoi: dict[str, Any] | None = None
    name: str | None = None


class OutputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9_.\-]{1,64}$")
    put_url: str | None = None
    key: str | None = None  # the object key the URL points to, echoed back in artifacts
    content_type: str | None = None


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")
    capability: str
    capability_version: str | None = None
    inputs: list[InputRef] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    outputs: list[OutputSpec] = Field(default_factory=list)
    deadline_s: int = Field(600, ge=1, le=12 * 3600)


class Metric(BaseModel):
    name: str
    value: float | int | None
    unit: str


class Artifact(BaseModel):
    name: str
    key: str
    bytes: int
    sha256: str
    content_type: str | None = None
    uploaded: bool = True
