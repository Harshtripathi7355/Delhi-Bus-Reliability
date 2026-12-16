"""Fetch the static GTFS schedule, when there is one to fetch.

The realtime feed carries no schedule (docs/data_profile.md), so stops, shapes and planned times
all have to come from a static GTFS zip. The Delhi Transport Stack catalogue lists one, but the
API key does not serve it and the download needs a browser, so this is written to be ready rather
than to work today: set `DTS_STATIC_URL` and it runs; leave it unset and it says so and stops.

Whatever arrives is checked before it is kept. A zip missing `stops.txt` is not a schedule, and an
HTML error page saved as `gtfs.zip` has sunk more than one pipeline.

    python -m ingest.fetch_static --dest data/static
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv

log = logging.getLogger("fetch_static")

# A GTFS zip without these is not one. calendar.txt is excluded on purpose: a feed may use
# calendar_dates.txt instead, and both are valid.
REQUIRED = ("agency.txt", "routes.txt", "trips.txt", "stops.txt", "stop_times.txt")


class StaticFeedError(RuntimeError):
    """The download did not produce a usable GTFS zip."""


def static_url() -> str | None:
    """The configured static GTFS URL, or None when there is none."""
    load_dotenv()
    url = (os.environ.get("DTS_STATIC_URL") or "").strip()
    return url or None


def check_zip(path: Path) -> list[str]:
    """Names inside the zip, or raise if it is not a GTFS zip."""
    if not zipfile.is_zipfile(path):
        head = path.read_bytes()[:200]
        raise StaticFeedError(
            f"{path.name} is not a zip ({path.stat().st_size} bytes). First bytes: {head!r}"
        )
    with zipfile.ZipFile(path) as zf:
        names = {Path(n).name for n in zf.namelist()}
        if bad := zf.testzip():
            raise StaticFeedError(f"corrupt member in {path.name}: {bad}")
    if missing := [r for r in REQUIRED if r not in names]:
        raise StaticFeedError(f"{path.name} is missing {', '.join(missing)}")
    return sorted(names)


def fetch(url: str, api_key: str | None, dest_dir: Path, timeout: float = 120.0) -> Path:
    """Download the zip, check it, and land it under `dest_dir` named by the UTC date."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    headers = {"x-api-key": api_key} if api_key else {}
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    final = dest_dir / f"gtfs_{stamp}.zip"

    # Written to a temporary file first: a half-downloaded zip under data/static would be picked
    # up by the next step as if it were whole.
    with tempfile.NamedTemporaryFile(dir=dest_dir, suffix=".part", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        try:
            with httpx.stream("GET", url, headers=headers, timeout=timeout,
                              follow_redirects=True) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes():
                    tmp.write(chunk)
        except httpx.HTTPError as exc:
            tmp.close()
            tmp_path.unlink(missing_ok=True)
            raise StaticFeedError(f"download failed: {exc}") from exc

    try:
        names = check_zip(tmp_path)
    except StaticFeedError:
        tmp_path.unlink(missing_ok=True)
        raise
    os.replace(tmp_path, final)
    log.info("wrote %s (%s bytes, %d files: %s)", final, f"{final.stat().st_size:,}",
             len(names), ", ".join(names[:8]))
    return final


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dest", default="data/static")
    ap.add_argument("--url", default=None, help="overrides DTS_STATIC_URL")
    ap.add_argument("--require", action="store_true",
                    help="fail instead of exiting 0 when no URL is configured")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    url = args.url or static_url()
    if not url:
        msg = ("no static GTFS URL configured (set DTS_STATIC_URL). "
               "The catalogue lists a schedule but the API key does not serve it; "
               "see docs/data_profile.md.")
        if args.require:
            log.error("%s", msg)
            return 1
        log.warning("%s Nothing to do.", msg)
        return 0

    load_dotenv()
    fetch(url, os.environ.get("DTS_API_KEY"), Path(args.dest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
