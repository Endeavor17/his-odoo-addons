import logging
from datetime import datetime, timedelta

import pytz
from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
)


def his_tz(calendar, employee=None):
    return pytz.timezone(calendar.tz or (employee and employee.tz) or "Africa/Algiers")


class HisHrPunch(models.Model):
    _name = "his.hr.punch"
    _description = "Turnstile Punch"
    _order = "timestamp desc, id desc"
    _rec_name = "personnel_id"

    personnel_id = fields.Char(string="ZK Personnel ID", required=True, index=True, readonly=True)
    employee_id = fields.Many2one("hr.employee", index=True, readonly=True, ondelete="set null")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    timestamp = fields.Datetime(required=True, readonly=True)
    device = fields.Char(readonly=True)
    direction = fields.Selection([("in", "In"), ("out", "Out")], readonly=True)
    work_date = fields.Date(compute="_compute_work_date", store=True, index=True, readonly=True)

    _his_punch_uniq = models.UniqueIndex("(personnel_id, timestamp, COALESCE(device, ''))")

    @api.depends("timestamp", "employee_id", "employee_id.resource_calendar_id.his_day_start_hour")
    def _compute_work_date(self):
        default_calendar = self.env.company.sudo().resource_calendar_id
        for punch in self:
            employee = punch.employee_id.sudo()
            calendar = employee.resource_calendar_id or default_calendar
            local = pytz.utc.localize(punch.timestamp).astimezone(his_tz(calendar, employee)).replace(tzinfo=None)
            punch.work_date = (local - timedelta(hours=calendar.his_day_start_hour or 0)).date()

    @api.model
    def _his_parse_timestamp(self, value, tz):
        """Heure locale du campus (fichier ou lecteur) -> UTC naif."""
        if isinstance(value, datetime):
            local = value.replace(tzinfo=None)
        else:
            text = str(value or "").strip()
            local = None
            for fmt in _FORMATS:
                try:
                    local = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            if local is None:
                return None
        return tz.localize(local).astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def his_import_rows(self, rows):
        """Point d'entree unique des pointages : fichier importe ou lecteur des
        tourniquets par l'API externe. Chaque ligne : personnel_id, timestamp
        (heure locale), device, direction (in/out, facultatif). Idempotent."""
        self.check_access("create")
        Punch = self.sudo()
        tz = his_tz(self.env.company.sudo().resource_calendar_id)
        parsed, duplicates, invalid = {}, 0, 0
        for row in rows:
            pid = str(row.get("personnel_id") or "").strip()
            if pid.endswith(".0"):  # identifiant lu comme nombre dans un XLSX
                pid = pid[:-2]
            stamp = self._his_parse_timestamp(row.get("timestamp"), tz)
            if not pid or not stamp:
                invalid += 1
                continue
            key = (pid, stamp, str(row.get("device") or "").strip())
            if key in parsed:
                duplicates += 1
                continue
            direction = str(row.get("direction") or "").strip().lower()
            parsed[key] = direction if direction in ("in", "out") else False
        if parsed:
            known = {
                (p.personnel_id, p.timestamp, p.device or "")
                for p in Punch.search(
                    [
                        ("personnel_id", "in", list({k[0] for k in parsed})),
                        ("timestamp", ">=", min(k[1] for k in parsed)),
                        ("timestamp", "<=", max(k[1] for k in parsed)),
                    ]
                )
            }
            duplicates += len(parsed.keys() & known)
            for key in known:
                parsed.pop(key, None)
        employees = self.env["hr.employee"].sudo().search([("his_zk_personnel_id", "in", list({k[0] for k in parsed}))])
        # shortcut: un identifiant ZK par societe ; sur deux societes, le premier salarie gagne.
        by_pid = {}
        for emp in employees:
            by_pid.setdefault(emp.his_zk_personnel_id, emp)
        punches = Punch.create(
            [
                {
                    "personnel_id": pid,
                    "timestamp": stamp,
                    "device": device or False,
                    "direction": direction,
                    "employee_id": by_pid[pid].id if pid in by_pid else False,
                }
                for (pid, stamp, device), direction in parsed.items()
            ]
        )
        punches._his_after_import()
        return {
            "created": len(punches),
            "duplicates": duplicates,
            "unmatched": len(punches.filtered(lambda p: not p.employee_id)),
            "invalid": invalid,
        }

    def _his_after_import(self):
        """Les presences des jours touches sont refaites ; les jours deja passes
        sont recompares a l'horaire (un import tardif corrige les anomalies)."""
        matched = self.filtered("employee_id")
        pairs = {(p.employee_id, p.work_date) for p in matched}
        self._his_rebuild_attendances(pairs)
        today = fields.Date.context_today(self)
        for day in sorted({d for _emp, d in pairs if d < today}):
            self.env["his.hr.time.anomaly"]._his_match_day(day)

    @api.model
    def _his_rebuild_attendances(self, pairs):
        """Une presence par salarie et jour de travail : premier pointage =
        arrivee, dernier = depart. Une presence saisie par la RH n'est jamais
        touchee ; le jour qu'elle chevauche n'est pas reconstruit."""
        Attendance = self.env["hr.attendance"].sudo()
        for employee, day in pairs:
            punches = self.sudo().search(
                [("employee_id", "=", employee.id), ("work_date", "=", day)], order="timestamp"
            )
            mine = Attendance.search(
                [("employee_id", "=", employee.id), ("his_from_punches", "=", True), ("his_work_date", "=", day)]
            )
            if len(punches) < 2:
                mine.unlink()
                continue
            check_in, check_out = punches[0].timestamp, punches[-1].timestamp
            typed = Attendance.search_count(
                [
                    ("employee_id", "=", employee.id),
                    ("his_from_punches", "=", False),
                    ("check_in", "<", check_out),
                    "|",
                    ("check_out", "=", False),
                    ("check_out", ">", check_in),
                ],
                limit=1,
            )
            if typed:
                mine.unlink()
                continue
            vals = {"check_in": check_in, "check_out": check_out}
            try:
                with self.env.cr.savepoint():
                    if mine:
                        if (mine[0].check_in, mine[0].check_out) != (check_in, check_out):
                            mine[0].write(vals)
                        mine[1:].unlink()
                    else:
                        Attendance.create(
                            {**vals, "employee_id": employee.id, "his_from_punches": True, "his_work_date": day}
                        )
            except ValidationError:
                # Chevauche un autre jour (horaire de nuit mal regle) : les pointages restent, la RH tranche.
                _logger.warning("Attendance of %s on %s not rebuilt (overlap)", employee.name, day, exc_info=True)
