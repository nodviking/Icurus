"""Open-Meteo forecast and archive (spec p. 46 to 47). Free limits 600 per minute, 5,000 per hour,
10,000 per day, shared by every Open-Meteo connector; near the limit cached data is served with a
warning. Host names are verify at build; the setting `openmeteo_base` overrides them."""

from __future__ import annotations

from datetime import timedelta

from icurus.core.config import settings
from icurus.data import base
from icurus.data.base import Connector, RateLimit, is_recent, ttl_for
from icurus.data.geo import point_of
from icurus.data.http import client
from icurus.engine.errors import EngineError

HOSTS = {"forecast": "https://api.open-meteo.com", "archive": "https://archive-api.open-meteo.com", "air_quality": "https://air-quality-api.open-meteo.com", "marine": "https://marine-api.open-meteo.com", "flood": "https://flood-api.open-meteo.com", "climate": "https://climate-api.open-meteo.com"}
LIMIT = RateLimit(per_minute=600, per_hour=5000, per_day=10000)
LICENCE = "CC BY 4.0 (Open-Meteo)"
UNITS = {"°C": "degC", "%": "percent", "mm": "mm", "m/s": "m/s", "km/h": "km/h", "°": "deg", "hPa": "hPa", "μg/m³": "ug/m^3", "m": "m", "": "1"}


def _host(api: str) -> str:
    return settings().openmeteo_base.get(api, HOSTS[api])


def to_series(d: dict, block: str, lat: float, lon: float) -> dict:
    data, units = d.get(block) or {}, d.get(f"{block}_units") or {}
    times = [t + ("Z" if len(t) > 10 else "T00:00Z") for t in data.get("time", [])]
    variables = {k: {"values": v, "unit": UNITS.get(units.get(k, ""), units.get(k, ""))} for k, v in data.items() if k != "time"}
    return {"times": times, "variables": variables, "lat": d.get("latitude", lat), "lon": d.get("longitude", lon), "elevation_m": d.get("elevation"), "cadence": "1h" if block == "hourly" else "1d"}


class _OpenMeteo(Connector):
    produces = "point_timeseries"
    licence = LICENCE
    attribution = "Weather data by Open-Meteo.com (CC BY 4.0)"
    rate = LIMIT
    api = "forecast"
    rate_group = "openmeteo"

    async def _call(self, path: str, params: dict) -> dict:
        async with client(timeout=60) as http:
            r = await http.get(_host(self.api) + path, params=params)
        if r.status_code == 429:
            from icurus.data.base import RateLimited

            raise RateLimited(self.id)
        if r.status_code >= 400:
            raise EngineError("input_unavailable", f"Open-Meteo answered {r.status_code}: {r.text[:120]}")
        return r.json()


class OpenMeteoForecast(_OpenMeteo):
    id = "data.openmeteo.forecast"
    ttl_kind = "forecast"

    async def fetch(self, target, iv, params):
        lat, lon = point_of(target)
        hourly = params.get("hourly", "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,precipitation")
        q = {"latitude": lat, "longitude": lon, "hourly": hourly, "timezone": "GMT", "wind_speed_unit": "ms"}
        if iv is not None:
            q |= {"start_date": iv.start.date().isoformat(), "end_date": (iv.end - timedelta(seconds=1)).date().isoformat()}
        return to_series(await self._call("/v1/forecast", q), "hourly", lat, lon)


class OpenMeteoArchive(_OpenMeteo):
    id = "data.openmeteo.archive"
    api = "archive"

    def ttl(self, iv, params):
        return ttl_for("recent") if iv is None or is_recent(iv.end) else ttl_for("archive")

    async def fetch(self, target, iv, params):
        if iv is None:
            raise EngineError("invalid_input", "The weather archive needs a time window.")
        lat, lon = point_of(target)
        end = min(iv.end - timedelta(seconds=1), base.now() - timedelta(days=5))  # ERA5 arrives about 5 days late
        daily = params.get("daily", "temperature_2m_max,temperature_2m_mean,temperature_2m_min,precipitation_sum,relative_humidity_2m_mean,wind_speed_10m_max")
        q = {"latitude": lat, "longitude": lon, "start_date": iv.start.date().isoformat(), "end_date": end.date().isoformat(), "daily": daily, "timezone": "GMT", "wind_speed_unit": "ms"}
        out = to_series(await self._call("/v1/archive", q), "daily", lat, lon)
        out["reanalysis"] = "ERA5 and ERA5-Land through Open-Meteo"
        return out


def _window(iv, default_days: int = 7) -> dict:
    if iv is None:
        return {"forecast_days": default_days}
    return {"start_date": iv.start.date().isoformat(), "end_date": (iv.end - timedelta(seconds=1)).date().isoformat()}


class OpenMeteoMarine(_OpenMeteo):
    """Wave height, period and direction at a point (hourly)."""

    id = "data.openmeteo.marine"
    api = "marine"
    ttl_kind = "forecast"

    async def fetch(self, target, iv, params):
        lat, lon = point_of(target)
        hourly = params.get("hourly", "wave_height,wave_period,wave_direction,sea_surface_temperature")
        d = await self._call("/v1/marine", {"latitude": lat, "longitude": lon, "hourly": hourly, "timezone": "GMT"} | _window(iv))
        return to_series(d, "hourly", lat, lon)


class OpenMeteoAirQuality(_OpenMeteo):
    """Particulate matter, gases and the US AQI at a point (CAMS, hourly)."""

    id = "data.openmeteo.air_quality"
    api = "air_quality"
    ttl_kind = "forecast"
    attribution = "Air quality data by Open-Meteo.com (CC BY 4.0), based on CAMS"

    async def fetch(self, target, iv, params):
        lat, lon = point_of(target)
        hourly = params.get("hourly", "pm2_5,pm10,nitrogen_dioxide,ozone,us_aqi")
        d = await self._call("/v1/air-quality", {"latitude": lat, "longitude": lon, "hourly": hourly, "timezone": "GMT"} | _window(iv, 5))
        return to_series(d, "hourly", lat, lon)


class OpenMeteoFlood(_OpenMeteo):
    """Daily river discharge from GloFAS, past and forecast, at the nearest river cell."""

    id = "data.openmeteo.flood"
    api = "flood"
    ttl_kind = "forecast"
    attribution = "Flood data by Open-Meteo.com (CC BY 4.0), based on GloFAS"

    async def fetch(self, target, iv, params):
        lat, lon = point_of(target)
        q = {"latitude": lat, "longitude": lon, "daily": params.get("daily", "river_discharge")}
        q |= _window(iv, 30) if iv else {"past_days": 30, "forecast_days": 30}
        return to_series(await self._call("/v1/flood", q), "daily", lat, lon)


class OpenMeteoClimate(_OpenMeteo):
    """Downscaled CMIP6 daily projections at a point (model output, not observations)."""

    id = "data.openmeteo.climate"
    api = "climate"
    ttl_kind = "archive"
    attribution = "Climate data by Open-Meteo.com (CC BY 4.0), based on CMIP6 (HighResMIP)"

    async def fetch(self, target, iv, params):
        if iv is None:
            raise EngineError("invalid_input", "Climate projections need a time window.")
        lat, lon = point_of(target)
        q = {"latitude": lat, "longitude": lon, "models": params.get("models", "MRI_AGCM3_2_S"), "daily": params.get("daily", "temperature_2m_mean,temperature_2m_max,precipitation_sum")} | _window(iv)
        out = to_series(await self._call("/v1/climate", q), "daily", lat, lon)
        out["model"] = q["models"]
        return out
