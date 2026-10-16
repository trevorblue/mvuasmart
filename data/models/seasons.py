"""Season blocks and the holdout vault.

A season block S runs from S-07-01 to (S+1)-06-30, so one block holds a whole
Oct-Jan harvest and its lead-up. Blocks are assigned to train, calibration or
holdout; holdout blocks are sealed until predictions are frozen (see
NGAO_DATA_PIPELINE.md section 8).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os

import pandas as pd

# Uasin Gishu: 2019 and 2021 are the wet-harvest test seasons, 2020 fits calibration.
# Garissa: 2006 is the Rift Valley fever replay.
SPLITS: dict[str, dict[int, str]] = {
    "uasin_gishu": {
        **{y: "train" for y in range(2017, 2026) if y not in (2019, 2020, 2021)},
        2020: "calibration",
        2019: "holdout",
        2021: "holdout",
    },
    # Garissa carries both eras: the 1981-2006 window used by the Rift Valley fever
    # replay, and the 2017-2025 forecast seasons used by A1 and A2.
    "garissa": {
        2006: "holdout",
        **{y: "train" for y in range(1981, 2006)},
        **{y: "train" for y in range(2017, 2026) if y not in (2019, 2020, 2021)},
        2020: "calibration",
        2019: "holdout",
        2021: "holdout",
    },
}

# The other eastern counties get the SAME discipline as Uasin Gishu rather than
# defaulting to "train" for every season, which is what split_for() would otherwise do.
# Without this a new county would silently have no holdout at all and its scores would
# be training scores wearing a holdout's name.
for _county in ("wajir", "mandera", "tana_river", "kilifi"):
    SPLITS[_county] = {
        **{y: "train" for y in range(2017, 2026) if y not in (2019, 2020, 2021)},
        2020: "calibration",
        2019: "holdout",
        2021: "holdout",
    }

MANIFEST_DIR = os.path.join(os.path.dirname(__file__), "..", "manifests")


def season_block(d) -> int:
    """The season block a date belongs to (July starts a new block)."""
    d = pd.Timestamp(d)
    return int(d.year if d.month >= 7 else d.year - 1)


def split_of(county: str, d) -> str:
    """train / calibration / holdout for one date, defaulting to train."""
    return SPLITS.get(county, {}).get(season_block(d), "train")


def label_splits(df: pd.DataFrame, county: str, date_col: str = "feature_date") -> pd.DataFrame:
    out = df.copy()
    out["season_block"] = out[date_col].map(season_block)
    out["split"] = out[date_col].map(lambda d: split_of(county, d))
    return out


class SealedHoldout(Exception):
    """Raised when code tries to read sealed answers it is not entitled to."""


def open_split(df: pd.DataFrame, split: str, purpose: str) -> pd.DataFrame:
    """The only sanctioned way to read a split.

    train       -> any purpose
    calibration -> 'calibrate' only
    holdout     -> 'replay' (caller must still filter on available_ts) or 'score'
                   (only once a predictions manifest exists)
    """
    rows = df[df["split"] == split]
    if split == "train":
        return rows
    if split == "calibration":
        if purpose != "calibrate":
            raise SealedHoldout(f"calibration data is for 'calibrate', not {purpose!r}")
        return rows
    if split == "holdout":
        if purpose == "replay":
            return rows
        if purpose == "score":
            if not _any_manifest():
                raise SealedHoldout(
                    "holdout answers stay sealed until predictions are frozen: "
                    "write a manifest with freeze() first"
                )
            return rows
        raise SealedHoldout(f"holdout is sealed against purpose {purpose!r}")
    raise ValueError(f"unknown split {split!r}")


def _any_manifest() -> bool:
    return os.path.isdir(MANIFEST_DIR) and any(
        f.endswith(".json") for f in os.listdir(MANIFEST_DIR)
    )


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def freeze(name: str, predictions_path: str, commit: str, inputs: list[str]) -> str:
    """Record predictions + input hashes so holdout answers can be opened honestly."""
    os.makedirs(MANIFEST_DIR, exist_ok=True)
    manifest = {
        "name": name,
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "commit": commit,
        "predictions": {"path": predictions_path, "sha256": sha256(predictions_path)},
        "inputs": {p: sha256(p) for p in inputs if os.path.exists(p)},
    }
    path = os.path.join(MANIFEST_DIR, f"{name}.json")
    with open(path, "w") as fh:
        json.dump(manifest, fh, indent=2)
    return path


def check_frozen(name: str, predictions_path: str) -> dict:
    """Refuse to score if the predictions changed after they were frozen."""
    path = os.path.join(MANIFEST_DIR, f"{name}.json")
    with open(path) as fh:
        manifest = json.load(fh)
    now = sha256(predictions_path)
    if now != manifest["predictions"]["sha256"]:
        raise SealedHoldout(
            f"{predictions_path} changed after freezing; scoring it would not be honest"
        )
    return manifest
