"""Relais des pointages ZKBioSecurity vers Odoo.

Tourne sur le serveur ZKBioSecurity (tache planifiee toutes les 15 minutes) :
lit les passages des tourniquets des N derniers jours dans la base de
ZKBioSecurity (compte en lecture seule, via le client psql livre avec elle)
et les envoie a Odoo (his.hr.punch.his_import_rows, API JSON-2, cle d'API du
compte de service). Odoo ignore les doublons : renvoyer les memes jours ne
cree rien, un passage manque se rattrape au suivant. Bibliotheque standard
seulement : rien a installer a part Python.

    python zk_relay.py --config zk_relay.ini [--dry-run]
"""

import argparse
import configparser
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta

_logger = logging.getLogger("zk_relay")
TOTAL_KEYS = ("created", "duplicates", "unmatched", "invalid", "own")


def load_config(path):
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(path, encoding="utf-8"):
        raise FileNotFoundError(path)
    return cfg


def read_events(cfg, since):
    """Les passages depuis `since` : une liste de [pin, horodatage, lecteur, etat]."""
    db = cfg["db"]
    cmd = [
        db["psql"],
        "-h",
        db["host"],
        "-p",
        db["port"],
        "-U",
        db["user"],
        "-d",
        db["dbname"],
        "-X",
        "-A",
        "-t",
        "-F",
        "\t",
        "-v",
        "ON_ERROR_STOP=1",
        "-v",
        "since=%s" % since.strftime("%Y-%m-%d %H:%M:%S"),
        "-c",
        db["query"],
    ]
    env = dict(os.environ, PGPASSWORD=db["password"])
    # Commande tiree de la config du serveur, sans shell.
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=600)  # noqa: S603
    if result.returncode:
        raise RuntimeError("psql failed (%s): %s" % (result.returncode, result.stderr.strip()))
    return [line.split("\t") for line in result.stdout.splitlines() if line.strip()]


def _states(cfg, key):
    return {s.strip() for s in cfg["db"].get(key, "").split(",") if s.strip()}


def to_rows(cfg, events):
    """Les lignes attendues par his_import_rows ; un passage sans badge est ignore."""
    ins, outs = _states(cfg, "in_states"), _states(cfg, "out_states")
    rows = []
    for event in events:
        pin, stamp, device, state = ([*event, "", "", "", ""])[:4]
        pin, state = pin.strip(), state.strip()
        if not pin:
            continue
        direction = "in" if state in ins else "out" if state in outs else ""
        rows.append({"personnel_id": pin, "timestamp": stamp.strip(), "device": device.strip(), "direction": direction})
    return rows


def push(cfg, rows):
    """Envoie les lignes par paquets ; renvoie les totaux d'Odoo."""
    odoo = cfg["odoo"]
    url = "%s/json/2/his.hr.punch/his_import_rows" % odoo["url"].rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise ValueError("odoo url must be http(s): %s" % odoo["url"])
    size = int(odoo.get("chunk_size", "1000"))
    totals = dict.fromkeys(TOTAL_KEYS, 0)
    for start in range(0, len(rows), size):
        request = urllib.request.Request(  # noqa: S310 (schema verifie plus haut)
            url,
            data=json.dumps({"rows": rows[start : start + size]}).encode(),
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": "bearer %s" % odoo["api_key"],
                "X-Odoo-Database": odoo["db"],
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
            answer = json.loads(response.read() or b"{}")
        for key in TOTAL_KEYS:
            totals[key] += int(answer.get(key) or 0)
    return totals


def _setup_logging(cfg):
    log_file = cfg["run"].get("log_file", "") if cfg.has_section("run") else ""
    handler = (
        logging.handlers.RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        if log_file
        else logging.StreamHandler()
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _logger.handlers[:] = [handler]
    _logger.setLevel(logging.INFO)


def main(argv=None):
    parser = argparse.ArgumentParser(description="ZKBioSecurity -> Odoo punches")
    parser.add_argument("--config", required=True)
    parser.add_argument("--dry-run", action="store_true", help="Print what would be sent, send nothing.")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        _setup_logging(cfg)
        since = datetime.now() - timedelta(days=int(cfg["run"].get("lookback_days", "3")))
        rows = to_rows(cfg, read_events(cfg, since))
        if args.dry_run:
            print("%d rows since %s" % (len(rows), since.strftime("%Y-%m-%d %H:%M")))
            for row in rows[:5]:
                print(json.dumps(row))
            return 0
        totals = push(cfg, rows) if rows else dict.fromkeys(TOTAL_KEYS, 0)
        _logger.info("read %d, %s", len(rows), ", ".join("%s %d" % (k, totals[k]) for k in TOTAL_KEYS))
        return 0
    # Toute erreur : une ligne de journal et un code de sortie, pour la tache planifiee.
    except Exception as exc:
        _logger.error("relay failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
