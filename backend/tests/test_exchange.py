"""The exchange bucket's spending guards: URLs are only issued while every limit has room, objects
over the size limit are deleted once measured, and everything expires after the retention period."""

from datetime import UTC, datetime, timedelta
from typing import ClassVar

import pytest
from sqlalchemy import delete, select

from icurus.core.config import settings
from icurus.db.models import ExchangeObject
from icurus.db.session import maker
from icurus.execution import exchange
from tests.helpers import signup

MB = 1024**2


class Missing(Exception):
    response: ClassVar[dict] = {"Error": {"Code": "404"}}


class FakeS3:
    def __init__(self):
        self.objects: dict[str, int] = {}
        self.deleted: list[str] = []

    def generate_presigned_url(self, op, Params, ExpiresIn):
        assert op == "put_object" and ExpiresIn == settings().exchange_put_ttl_s
        return f"https://r2.example/{Params['Bucket']}/{Params['Key']}?X-Amz-Signature=x"

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Missing()
        return {"ContentLength": self.objects[Key]}

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key, None)


@pytest.fixture
async def s3(monkeypatch):
    s = settings()
    for k, v in {"exchange_endpoint": "https://acct.r2.cloudflarestorage.com", "exchange_bucket": "icurus-exchange", "exchange_access_key": "a", "exchange_secret_key": "b"}.items():
        monkeypatch.setattr(s, k, v)
    fake = FakeS3()
    monkeypatch.setattr(exchange, "_client", fake)
    async with maker()() as db:
        await db.execute(delete(ExchangeObject))
        await db.commit()
    return fake


async def rows() -> list[ExchangeObject]:
    async with maker()() as db:
        return list((await db.scalars(select(ExchangeObject).order_by(ExchangeObject.key))).all())


async def test_nothing_is_issued_without_a_bucket(monkeypatch):
    monkeypatch.setattr(settings(), "exchange_endpoint", "")
    assert await exchange.issue("terra", "wt_none", "model.prithvi.flood_segmentation") == ([], None)


async def test_urls_only_for_files_the_capability_writes(s3):
    specs, why = await exchange.issue("terra", "wt_a", "model.prithvi.flood_segmentation")
    assert why is None and [o["name"] for o in specs] == ["mask", "probability"]
    assert all(o["put_url"].startswith("https://") and o["key"].endswith(f"/wt_a/{o['name']}") for o in specs)
    assert await exchange.issue("terra", "wt_b", "model.lunarfm.crater_detection") == ([], None)
    surya, _ = await exchange.issue("helios", "wt_c", "model.surya.forecast_1h", {"channels_out": ["aia171", "../x"]})
    assert [o["name"] for o in surya] == ["forecast_aia171"]  # prediction_nc is never asked for
    assert len(await rows()) == 3


async def test_oversized_uploads_are_deleted(s3):
    specs, _ = await exchange.issue("terra", "wt_big", "model.prithvi.burn_scar_segmentation")
    mask, prob = (o["key"] for o in specs)
    s3.objects[mask] = 3 * MB
    s3.objects[prob] = (settings().exchange_max_object_mb + 1) * MB
    arts = [{"name": "mask", "key": mask, "uploaded": True}, {"name": "probability", "key": prob, "uploaded": True}]
    out, warnings = await exchange.settle("wt_big", arts)
    assert out[0]["uploaded"] is True and out[1]["uploaded"] is False
    assert s3.deleted == [prob] and "over the" in warnings[0]
    by_key = {r.key: r for r in await rows()}
    assert by_key[mask].bytes == 3 * MB and by_key[mask].deleted_at is None
    assert by_key[prob].deleted_reason == "too_large"


async def test_limits_stop_new_urls(s3, monkeypatch):
    s = settings()
    monkeypatch.setattr(s, "exchange_daily_uploads", 3)
    assert (await exchange.issue("terra", "wt_1", "model.prithvi.flood_segmentation"))[0]
    specs, why = await exchange.issue("terra", "wt_2", "model.prithvi.flood_segmentation")
    assert specs == [] and "worker uploads" in why
    assert len(await rows()) == 2  # a refusal reserves nothing

    monkeypatch.setattr(s, "exchange_daily_uploads", 1000)
    # unmeasured objects count at the per-object maximum against storage
    monkeypatch.setattr(s, "exchange_max_total_gb", 3 * s.exchange_max_object_mb / 1024)
    specs, why = await exchange.issue("terra", "wt_3", "model.prithvi.flood_segmentation")
    assert specs == [] and "storage limit" in why
    await exchange.settle("wt_1", [])  # nothing was uploaded: measured at 0 bytes, room again
    assert (await exchange.issue("terra", "wt_4", "model.prithvi.flood_segmentation"))[0]

    monkeypatch.setattr(s, "exchange_max_total_gb", 9.0)
    monkeypatch.setattr(s, "exchange_month_class_a", 5)
    specs, why = await exchange.issue("terra", "wt_5", "model.prithvi.flood_segmentation")
    assert specs == [] and "upload operations" in why


async def test_cleanup_deletes_expired_objects(s3):
    specs, _ = await exchange.issue("cosmos", "wt_old", "model.zoobot.embedding")
    s3.objects[specs[0]["key"]] = MB
    assert await exchange.cleanup() == 0
    later = datetime.now(UTC) + timedelta(hours=settings().exchange_retention_h + 1)
    assert await exchange.cleanup(now=later) == 1
    assert s3.deleted == [specs[0]["key"]] and (await rows())[0].deleted_reason == "expired"
    assert await exchange.cleanup(now=later) == 0


async def test_admin_sees_usage(client, s3, monkeypatch):
    me = await signup(client)
    monkeypatch.setattr(settings(), "admin_emails", [me["email"]])
    await exchange.issue("terra", "wt_u", "model.lunarfm.ice_prospectivity")
    body = (await client.get("/admin/exchange")).json()
    assert body["configured"] is True and body["usage"]["month_class_a"] == 1
    assert body["limits"]["max_total_bytes"] == int(settings().exchange_max_total_gb * 1024**3)
