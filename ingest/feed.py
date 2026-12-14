"""Fetch and decode the Delhi GTFS-RT VehiclePositions feed.

The Delhi Transport Stack backend wants the API key in the ``x-api-key`` header
(not as a ``?key=`` query param, as the older OTD docs said).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx
from dotenv import load_dotenv
from google.transit import gtfs_realtime_pb2

DEFAULT_URL = (
    "https://dts-backend.transportstack.in/api/dataset/otd/get-file"
    "?agency=delhi-buses&category=realtime_gtfs&filename=VehiclePositions.pb"
)


@dataclass(frozen=True)
class FeedConfig:
    url: str
    api_key: str

    @classmethod
    def from_env(cls) -> FeedConfig:
        load_dotenv()
        key = os.environ.get("DTS_API_KEY", "").strip()
        if not key:
            raise RuntimeError("DTS_API_KEY is not set (copy .env.example to .env and fill it)")
        url = os.environ.get("DTS_VEHICLE_POSITIONS_URL", "").strip() or DEFAULT_URL
        return cls(url=url, api_key=key)


class FeedError(Exception):
    """The feed answered, but not with a usable protobuf."""


def fetch_raw(client: httpx.Client, cfg: FeedConfig, timeout_s: float = 20.0) -> bytes:
    resp = client.get(cfg.url, headers={"x-api-key": cfg.api_key}, timeout=timeout_s)
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "")
    # The portal's front-end host answers 200 text/html for unknown paths; catch that.
    if "html" in ctype or "json" in ctype:
        raise FeedError(f"unexpected content-type {ctype!r}: {resp.text[:200]!r}")
    return resp.content


def decode(raw: bytes) -> gtfs_realtime_pb2.FeedMessage:
    msg = gtfs_realtime_pb2.FeedMessage()
    try:
        msg.ParseFromString(raw)
    except Exception as exc:  # protobuf raises DecodeError
        raise FeedError(f"protobuf decode failed: {exc}") from exc
    if not msg.HasField("header"):
        raise FeedError("feed has no header")
    return msg


def header_timestamp(raw: bytes) -> int:
    return int(decode(raw).header.timestamp)
