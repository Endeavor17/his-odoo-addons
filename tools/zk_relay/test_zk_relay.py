"""Tests du relais ZKBioSecurity -> Odoo (bibliotheque standard seulement).

Lancer : python -m unittest discover -s tools/zk_relay -p "test_*.py"
"""

import configparser
import io
import json
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import zk_relay


def make_cfg(**odoo):
    cfg = configparser.ConfigParser()
    cfg.read_dict(
        {
            "db": {
                "psql": "psql",
                "host": "127.0.0.1",
                "port": "5442",
                "dbname": "biosecurity-boot",
                "user": "zk_relay",
                "password": "secret",
                "query": "SELECT 1",
                "in_states": "0",
                "out_states": "1",
            },
            "odoo": {"url": "https://odoo.example", "db": "his", "api_key": "KEY", "chunk_size": "1000", **odoo},
            "run": {"lookback_days": "3", "log_file": ""},
        }
    )
    return cfg


def psql_output(*rows):
    return subprocess.CompletedProcess([], 0, stdout="".join("\t".join(r) + "\n" for r in rows), stderr="")


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def odoo_answer(created=0, duplicates=0, unmatched=0, invalid=0, own=0):
    body = {"created": created, "duplicates": duplicates, "unmatched": unmatched, "invalid": invalid, "own": own}
    return FakeResponse(json.dumps(body).encode())


EVENTS = [
    ["1001", "2027-03-09 07:58:12", "Tripode A-In", "0"],
    ["1001", "2027-03-09 16:31:40", "Tripode A-Out", "1"],
    ["1002", "2027-03-09 08:02:00", "Tripode B", "7"],
]


class TestRelay(unittest.TestCase):
    def test_to_rows_maps_direction(self):
        rows = zk_relay.to_rows(make_cfg(), EVENTS)
        self.assertEqual([r["direction"] for r in rows], ["in", "out", ""])
        self.assertEqual(
            rows[0],
            {"personnel_id": "1001", "timestamp": "2027-03-09 07:58:12", "device": "Tripode A-In", "direction": "in"},
        )

    def test_empty_pin_skipped(self):
        rows = zk_relay.to_rows(make_cfg(), [["", "2027-03-09 08:00:00", "T", "0"], ["  ", "x", "T", "0"], EVENTS[0]])
        self.assertEqual([r["personnel_id"] for r in rows], ["1001"])

    def test_read_events_runs_psql_with_since(self):
        with mock.patch("subprocess.run", return_value=psql_output(*EVENTS)) as run:
            events = zk_relay.read_events(make_cfg(), zk_relay.datetime(2027, 3, 6, 10, 0))
        self.assertEqual(events, EVENTS)
        args, kwargs = run.call_args
        self.assertIn("since=2027-03-06 10:00:00", args[0])
        self.assertEqual(kwargs["env"]["PGPASSWORD"], "secret")

    def test_push_chunks_and_sums(self):
        rows = [{"personnel_id": str(i), "timestamp": "t", "device": "d", "direction": ""} for i in range(2500)]
        answers = [odoo_answer(created=1000), odoo_answer(created=900, duplicates=100), odoo_answer(unmatched=500)]
        with mock.patch("urllib.request.urlopen", side_effect=answers) as urlopen:
            totals = zk_relay.push(make_cfg(), rows)
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(totals["created"], 1900)
        self.assertEqual(totals["duplicates"], 100)
        self.assertEqual(totals["unmatched"], 500)
        request = urlopen.call_args_list[0].args[0]
        self.assertEqual(request.full_url, "https://odoo.example/json/2/his.hr.punch/his_import_rows")
        self.assertEqual(request.get_header("Authorization"), "bearer KEY")
        self.assertEqual(request.get_header("X-odoo-database"), "his")
        self.assertEqual(len(json.loads(request.data)["rows"]), 1000)

    def test_rerun_is_idempotent_payload(self):
        # L'idempotence est celle d'Odoo : le relais renvoie exactement les memes lignes.
        cfg = make_cfg()
        self.assertEqual(zk_relay.to_rows(cfg, EVENTS), zk_relay.to_rows(cfg, EVENTS))

    def test_dry_run_does_not_post(self):
        with (
            mock.patch("zk_relay.load_config", return_value=make_cfg()),
            mock.patch("subprocess.run", return_value=psql_output(*EVENTS)),
            mock.patch("urllib.request.urlopen") as urlopen,
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            code = zk_relay.main(["--config", "x.ini", "--dry-run"])
        self.assertEqual(code, 0)
        urlopen.assert_not_called()
        self.assertIn("3", out.getvalue())

    def test_http_error_exit_1(self):
        error = urllib.error.HTTPError("u", 401, "Unauthorized", {}, io.BytesIO(b"{}"))
        with (
            mock.patch("zk_relay.load_config", return_value=make_cfg()),
            mock.patch("subprocess.run", return_value=psql_output(*EVENTS)),
            mock.patch("urllib.request.urlopen", side_effect=error),
        ):
            self.assertEqual(zk_relay.main(["--config", "x.ini"]), 1)

    def test_psql_failure_exit_1(self):
        failed = subprocess.CompletedProcess([], 2, stdout="", stderr="FATAL: password authentication failed")
        with (
            mock.patch("zk_relay.load_config", return_value=make_cfg()),
            mock.patch("subprocess.run", return_value=failed),
            mock.patch("urllib.request.urlopen") as urlopen,
        ):
            self.assertEqual(zk_relay.main(["--config", "x.ini"]), 1)
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
