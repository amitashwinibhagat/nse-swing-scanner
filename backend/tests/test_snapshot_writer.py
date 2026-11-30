"""Tests for backend/scripts/snapshot_writer.py (B1 plan item)."""
import datetime
import json
import os
import sys
import tempfile
import unittest

# Allow `import scripts.snapshot_writer` when pytest runs from backend/
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.abspath(os.path.join(HERE, "..", "scripts"))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import snapshot_writer  # noqa: E402


def _make_latest(generated_at: str, gate_pass: bool = True) -> dict:
    return {
        "generated_at": generated_at,
        "universe_size": 1,
        "gate_pass_count": 1 if gate_pass else 0,
        "stocks": [
            {
                "symbol": "RELIANCE",
                "gate_pass": gate_pass,
                "swing_score": 78.5,
                "current_price": 2900.0,
            }
        ],
    }


class TestSlotDerivation(unittest.TestCase):
    def test_am_slot(self):
        self.assertEqual(snapshot_writer.slot_for_generated_at("2026-07-18T03:31:00+00:00"), "am")
        self.assertEqual(snapshot_writer.slot_for_generated_at("2026-07-18T07:59:00+00:00"), "am")

    def test_pm_slot(self):
        self.assertEqual(snapshot_writer.slot_for_generated_at("2026-07-18T10:31:00+00:00"), "pm")
        self.assertEqual(snapshot_writer.slot_for_generated_at("2026-07-18T23:59:00+00:00"), "pm")

    def test_invalid_input_raises(self):
        with self.assertRaises(ValueError):
            snapshot_writer.slot_for_generated_at("not-a-date")


class TestWriteSnapshot(unittest.TestCase):
    def test_writes_minified_file_and_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            latest = os.path.join(tmp, "latest_scan.json")
            snaps = os.path.join(tmp, "snapshots")
            with open(latest, "w") as f:
                json.dump(_make_latest("2026-07-18T10:31:00+00:00"), f)

            fname, idx = snapshot_writer.write_snapshot(
                latest, snaps,
                slot="pm",
                generated_at_iso="2026-07-18T10:31:00+00:00",
                retention_days=90,
            )
            self.assertEqual(fname, "2026-07-18-pm.json")
            out = os.path.join(snaps, fname)
            self.assertTrue(os.path.exists(out))
            # Minified (no newlines inside the JSON object)
            with open(out) as f:
                text = f.read()
            self.assertNotIn("\n", text.strip())
            # Reload parses cleanly
            with open(out) as f:
                reloaded = json.load(f)
            self.assertEqual(reloaded["stocks"][0]["symbol"], "RELIANCE")

            idx_path = os.path.join(snaps, "history_index.json")
            with open(idx_path) as f:
                index = json.load(f)
            self.assertEqual(len(index), 1)
            self.assertEqual(index[0]["file"], fname)
            self.assertEqual(index[0]["gate_pass_count"], 1)

    def test_overwrites_same_slot_same_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            latest = os.path.join(tmp, "latest_scan.json")
            snaps = os.path.join(tmp, "snapshots")
            with open(latest, "w") as f:
                json.dump(_make_latest("2026-07-18T10:31:00+00:00"), f)
            snapshot_writer.write_snapshot(latest, snaps, slot="pm",
                                           generated_at_iso="2026-07-18T10:31:00+00:00",
                                           retention_days=90)
            with open(latest, "w") as f:
                json.dump(_make_latest("2026-07-18T10:35:00+00:00"), f)
            snapshot_writer.write_snapshot(latest, snaps, slot="pm",
                                           generated_at_iso="2026-07-18T10:35:00+00:00",
                                           retention_days=90)
            files = [n for n in os.listdir(snaps) if n.endswith(".json") and n != "history_index.json"]
            self.assertEqual(files, ["2026-07-18-pm.json"])
            idx_path = os.path.join(snaps, "history_index.json")
            with open(idx_path) as f:
                index = json.load(f)
            self.assertEqual(len(index), 1)

    def test_prune_drops_older_than_retention(self):
        with tempfile.TemporaryDirectory() as tmp:
            latest = os.path.join(tmp, "latest_scan.json")
            snaps = os.path.join(tmp, "snapshots")
            os.makedirs(snaps)
            # Seed: an old snapshot (120 days ago) + a fresh one (today)
            old_iso = (datetime.datetime.now(datetime.timezone.utc)
                       - datetime.timedelta(days=120)).strftime("%Y-%m-%dT10:30:00+00:00")
            new_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT10:30:00+00:00")
            old_date = old_iso[:10]

            with open(os.path.join(snaps, f"{old_date}-pm.json"), "w") as f:
                json.dump(_make_latest(old_iso), f)
            with open(os.path.join(snaps, "history_index.json"), "w") as f:
                json.dump([{
                    "date": old_date, "slot": "pm",
                    "file": f"{old_date}-pm.json",
                    "generated_at": old_iso,
                    "universe_size": 1, "gate_pass_count": 1,
                }], f)

            with open(latest, "w") as f:
                json.dump(_make_latest(new_iso), f)
            snapshot_writer.write_snapshot(latest, snaps, slot="pm",
                                           generated_at_iso=new_iso,
                                           retention_days=90)

            files = [n for n in os.listdir(snaps) if n.endswith(".json") and n != "history_index.json"]
            self.assertNotIn(f"{old_date}-pm.json", files)
            new_date = new_iso[:10]
            self.assertIn(f"{new_date}-pm.json", files)
            with open(os.path.join(snaps, "history_index.json")) as f:
                index = json.load(f)
            self.assertEqual(len(index), 1)
            self.assertEqual(index[0]["date"], new_date)


class TestCLI(unittest.TestCase):
    def test_cli_writes_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            latest = os.path.join(tmp, "latest_scan.json")
            snaps = os.path.join(tmp, "snapshots")
            with open(latest, "w") as f:
                json.dump(_make_latest("2026-07-18T03:31:00+00:00"), f)
            rc = snapshot_writer.main([
                "--latest", latest,
                "--snapshots", snaps,
                "--slot", "am",
                "--retention-days", "90",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(os.path.join(snaps, "2026-07-18-am.json")))

    def test_cli_missing_latest(self):
        rc = snapshot_writer.main([
            "--latest", "/nonexistent/path/latest_scan.json",
            "--snapshots", "/tmp/whatever",
            "--slot", "am",
        ])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()

def test_corrupt_history_index_is_rebuilt_not_truncated(tmp_path):
    """A corrupt index used to be replaced with just the new entry, silently
    orphaning every older snapshot (and blanking the frontend's diff strips)."""
    from snapshot_writer import rebuild_index_from_disk, write_snapshot

    latest = tmp_path / "latest_scan.json"
    latest.write_text(json.dumps({
        "generated_at": "2026-11-05T10:31:00+00:00",
        "universe_size": 3,
        "gate_pass_count": 1,
        "stocks": [{"symbol": "A", "gate_pass": True},
                   {"symbol": "B", "gate_pass": False},
                   {"symbol": "C", "gate_pass": False}],
    }))

    snaps = tmp_path / "snapshots"
    snaps.mkdir()
    write_snapshot(str(latest), str(snaps), slot="am",
                   generated_at_iso="2026-11-04T03:31:00+00:00", retention_days=90)
    write_snapshot(str(latest), str(snaps), slot="pm",
                   generated_at_iso="2026-11-04T10:31:00+00:00", retention_days=90)

    # Corrupt the index, then take a new snapshot.
    (snaps / "history_index.json").write_text("{not json")
    write_snapshot(str(latest), str(snaps), slot="am",
                   generated_at_iso="2026-11-05T03:31:00+00:00", retention_days=90)

    index = json.loads((snaps / "history_index.json").read_text())
    files = sorted(entry["file"] for entry in index)
    assert files == ["2026-11-04-am.json", "2026-11-04-pm.json", "2026-11-05-am.json"]
    assert len(rebuild_index_from_disk(str(snaps))) == 3


def test_compact_scan_payload_preserves_additive_penalty_fields():
    scan = {
        "generated_at": "2026-11-09T10:30:00+00:00",
        "stocks": [{
            "symbol": "ATUL",
            "gate_pass": True,
            "swing_score": 71.2,
            "base_score": 86.2,
            "relative_strength_penalty": 15.0,
            "market_correction_factor": 0.826,
            "score_version": "weights-2026-11-v2",
        }],
    }
    compact = snapshot_writer.compact_scan_payload(scan)
    row = compact["stocks"][0]
    assert row["base_score"] == 86.2
    assert row["relative_strength_penalty"] == 15.0
