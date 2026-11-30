#!/usr/bin/env python3
"""
snapshot_writer.py
Persists each completed scan as a dated, minified JSON file alongside an
index of all snapshots in the window. Implements the B1 plan item:

  - One snapshot per scan (named YYYY-MM-DD-{am|pm}.json)
  - Rolling 90-day prune (configurable via --retention-days)
  - history_index.json: sorted list of {date, slot, file, generated_at,
    gate_pass_count, universe_size}
  - Minified (no indent) to keep repo bloat manageable:
        ~500 stocks × ~30 fields × ~2 scans/day × 90 days ≈ 40-60 MB
    Pretty-printed latest_scan.json stays the load-bearing artifact.

Idempotent: re-running with the same (date, slot) overwrites in place.

Usage (from scan.yml):
    python backend/scripts/snapshot_writer.py \\
        --latest ../frontend/public/data/latest_scan.json \\
        --snapshots ../frontend/public/data/snapshots \\
        --retention-days 90 \\
        [--slot am|pm] [--now 2026-07-18T10:35:00Z]

Exit codes:
  0  success
  1  invalid arguments / file missing / IO error
  2  parsed input but history_index invariant broken (e.g. duplicate file)
"""
import argparse
import datetime
import json
import os
import re
import sys
from typing import List, Optional, Tuple

SNAPSHOT_FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(am|pm)\.json$")

# Snapshots serve the outcome tracker and the frontend's delta/receipts views;
# the full latest scan remains the detailed contract. Keeping only the fields
# those consumers need prevents every twice-daily snapshot from duplicating the
# full 1MB+ scan payload.
SNAPSHOT_STOCK_FIELDS = (
    "symbol",
    "company_name",
    "yf_ticker",
    "gate_pass",
    "swing_score",
    "base_score",
    "relative_strength_penalty",
    "current_price",
    "entry_zone_low",
    "entry_zone_high",
    "stop_loss",
    "target_1",
    "target_2",
    "confirmation_state",
    "sub_scores",
    "score_version",
    "market_index_pct_from_ema200",
    "market_correction_factor",
)


def compact_scan_payload(scan: dict) -> dict:
    """Return the stable, minimal snapshot contract."""
    compact = dict(scan)
    compact["snapshot_schema_version"] = 2
    compact["stocks"] = [
        {key: stock.get(key) for key in SNAPSHOT_STOCK_FIELDS if key in stock}
        for stock in scan.get("stocks", [])
        if isinstance(stock, dict)
    ]
    return compact


def parse_iso_utc(s: str) -> datetime.datetime:
    """Parse a YYYY-MM-DD or full ISO-8601 string; returns tz-aware UTC."""
    if "T" in s:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    else:
        dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def slot_for_generated_at(generated_at_iso: str, *, now: Optional[datetime.datetime] = None) -> str:
    """
    Derive the snapshot slot ('am' / 'pm') from the scan's generated_at.
    The two crons fire at 03:30 UTC (am, prior close) and 10:30 UTC (pm,
    same-day close). generated_at is set just before write_scan_output,
    so its UTC hour is a reliable discriminator in practice (within
    ±1 min of the cron fire time).
    """
    dt = parse_iso_utc(generated_at_iso)
    hour = dt.hour
    if hour < 8:
        return "am"
    return "pm"


def date_for_filename(generated_at_iso: str) -> str:
    """YYYY-MM-DD in UTC from the scan's generated_at."""
    dt = parse_iso_utc(generated_at_iso)
    return dt.strftime("%Y-%m-%d")


def write_snapshot(
    latest_path: str,
    snapshots_dir: str,
    *,
    slot: str,
    generated_at_iso: str,
    retention_days: int = 90,
) -> Tuple[str, dict]:
    """
    Reads latest_scan.json, writes a minified snapshot file, updates
    history_index.json, and prunes snapshots older than retention_days.

    Returns (snapshot_filename, history_index_dict).
    """
    if slot not in ("am", "pm"):
        raise ValueError(f"slot must be 'am' or 'pm'; got {slot!r}")
    if retention_days <= 0:
        raise ValueError(f"retention_days must be positive; got {retention_days}")

    if not os.path.exists(latest_path):
        raise FileNotFoundError(f"latest_scan.json not found at {latest_path}")
    os.makedirs(snapshots_dir, exist_ok=True)

    with open(latest_path, "r") as f:
        scan = json.load(f)

    if not isinstance(scan, dict) or "stocks" not in scan:
        raise ValueError("latest_scan.json is not a valid scan payload (missing 'stocks')")
    if not isinstance(scan["stocks"], list) or len(scan["stocks"]) == 0:
        raise ValueError("latest_scan.json has no stocks (refusing to snapshot empty universe)")

    if not generated_at_iso:
        generated_at_iso = scan.get("generated_at")
    if not generated_at_iso:
        raise ValueError("no generated_at provided or present in latest_scan.json")

    date_str = date_for_filename(generated_at_iso)
    filename = f"{date_str}-{slot}.json"
    out_path = os.path.join(snapshots_dir, filename)

    snapshot = compact_scan_payload(scan)

    # Minified write (smaller git footprint). Preserve insert order; do NOT
    # sort_keys — stock array order is meaningful (swing_score desc).
    with open(out_path, "w") as f:
        json.dump(snapshot, f, separators=(",", ":"), ensure_ascii=False)

    # Update history index
    index_path = os.path.join(snapshots_dir, "history_index.json")
    index: List[dict] = []
    if os.path.exists(index_path):
        try:
            with open(index_path, "r") as f:
                existing = json.load(f)
            if isinstance(existing, list):
                index = existing
            else:
                # Rebuild rather than silently truncating history: the frontend
                # diffs and the receipts strip both read this index, so an
                # empty index makes every "since last scan" surface disappear.
                print("::warning::history_index.json is not a list; rebuilding from disk")
                index = rebuild_index_from_disk(snapshots_dir)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"::warning::history_index.json unreadable ({exc}); rebuilding from disk")
            index = rebuild_index_from_disk(snapshots_dir)

    entry = {
        "date": date_str,
        "slot": slot,
        "file": filename,
        "generated_at": generated_at_iso,
        "universe_size": scan.get("universe_size", len(scan["stocks"])),
        "gate_pass_count": scan.get("gate_pass_count", sum(1 for s in scan["stocks"] if s.get("gate_pass"))),
    }

    # Replace any prior entry for this (date, slot).
    index = [e for e in index if not (e.get("date") == date_str and e.get("slot") == slot)]
    index.append(entry)
    index.sort(key=lambda e: (e.get("date", ""), e.get("slot", "")))

    prune_snapshots(
        snapshots_dir,
        index,
        retention_days,
        reference_date=datetime.date.fromisoformat(date_str),
    )

    with open(index_path, "w") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)

    return filename, {"entries": index, "file": filename}


def rebuild_index_from_disk(snapshots_dir: str) -> List[dict]:
    """
    Reconstruct history_index.json entries by scanning the snapshot directory.

    Used when the index is missing/corrupt. Each snapshot carries its own
    metadata (`generated_at`, `gate_pass_count`, `universe_size`), so nothing is
    lost — the previous behaviour was to write an index containing only the new
    entry, which silently orphaned every older snapshot.
    """
    entries: List[dict] = []
    if not os.path.isdir(snapshots_dir):
        return entries
    for name in sorted(os.listdir(snapshots_dir)):
        m = SNAPSHOT_FILENAME_RE.match(name)
        if not m:
            continue
        path = os.path.join(snapshots_dir, name)
        try:
            with open(path, "r") as f:
                scan = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(scan, dict):
            continue
        stocks = scan.get("stocks") or []
        entries.append({
            "date": m.group(1),
            "slot": m.group(2),
            "file": name,
            "generated_at": scan.get("generated_at"),
            "universe_size": scan.get("universe_size", len(stocks)),
            "gate_pass_count": scan.get(
                "gate_pass_count", sum(1 for s in stocks if s.get("gate_pass"))
            ),
        })
    entries.sort(key=lambda e: (e.get("date", ""), e.get("slot", "")))
    return entries


def prune_snapshots(
    snapshots_dir: str,
    index: List[dict],
    retention_days: int,
    *,
    reference_date: Optional[datetime.date] = None,
) -> None:
    """
    Drop snapshot files older than retention_days AND any index entries
    pointing at them. Index entries referencing non-existent files are
    also removed.
    """
    reference_date = reference_date or datetime.datetime.now(datetime.timezone.utc).date()
    cutoff = reference_date - datetime.timedelta(days=retention_days)
    kept: List[dict] = []
    for e in index:
        d = e.get("date")
        try:
            d_date = datetime.date.fromisoformat(d)
        except Exception:
            continue
        fname = e.get("file")
        fpath = os.path.join(snapshots_dir, fname) if fname else None
        # Drop entries that are too old, or that point at a missing file.
        if d_date < cutoff:
            if fpath and os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except OSError:
                    pass
            continue
        if not fname or not SNAPSHOT_FILENAME_RE.match(fname):
            continue
        if fpath is None or not os.path.exists(fpath):
            continue
        kept.append(e)

    # Sweep orphan files (in snapshots dir, no entry in index, and outside retention).
    if os.path.isdir(snapshots_dir):
        for name in os.listdir(snapshots_dir):
            if name == "history_index.json":
                continue
            m = SNAPSHOT_FILENAME_RE.match(name)
            if not m:
                continue
            try:
                f_date = datetime.date.fromisoformat(m.group(1))
            except ValueError:
                continue
            if f_date < cutoff:
                try:
                    os.remove(os.path.join(snapshots_dir, name))
                except OSError:
                    pass

    index.clear()
    index.extend(kept)


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Persist the latest scan as a dated, minified snapshot.")
    p.add_argument("--latest", required=True, help="Path to latest_scan.json")
    p.add_argument("--snapshots", required=True, help="Directory for snapshot files (created if missing)")
    p.add_argument("--slot", choices=["am", "pm"], default=None,
                   help="Snapshot slot; if omitted, derived from generated_at hour.")
    p.add_argument("--now", default=None, help="Override 'now' (UTC ISO); for tests.")
    p.add_argument("--retention-days", type=int, default=90,
                   help="Keep snapshots within this many days; default 90.")
    args = p.parse_args(argv)

    try:
        with open(args.latest, "r") as f:
            scan = json.load(f)
        generated_at = scan.get("generated_at", "")
        slot = args.slot or slot_for_generated_at(generated_at)
        filename, idx = write_snapshot(
            args.latest,
            args.snapshots,
            slot=slot,
            generated_at_iso=generated_at,
            retention_days=args.retention_days,
        )
    except FileNotFoundError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    except (ValueError, json.JSONDecodeError, OSError) as e:
        print(f"::error::snapshot_writer: {e}", file=sys.stderr)
        return 1

    kept = len(idx["entries"])
    print(f"snapshot_writer: wrote {filename}; index entries={kept}; retention={args.retention_days}d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
