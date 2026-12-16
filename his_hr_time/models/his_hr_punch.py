import logging
from datetime import datetime, timedelta

import pytz
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .hr_employee import HIS_DOUBLE_BADGE_MINUTES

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

    @api.depends("timestamp", "employee_id")
    def _compute_work_date(self):
        """Jour de travail = date locale, sauf avant l'heure de debut de journee
        de l'horaire de la VEILLE (poste de nuit) : horaire en vigueur ce
        jour-la, changement d'horaire compris, pas l'horaire actuel."""
        default_calendar = self.env.company.sudo().resource_calendar_id
        Shift = self.env["his.hr.shift.change"]
        for punch in self:
            employee = punch.employee_id.sudo()
            local = pytz.utc.localize(punch.timestamp).astimezone(
                his_tz(employee.resource_calendar_id or default_calendar, employee)
            )
            day = local.date()
            previous = day - timedelta(days=1)
            calendar = default_calendar
            if employee:
                calendar = (
                    Shift._his_calendar_for(employee, previous)
                    or employee._get_version(previous).resource_calendar_id
                    or employee.resource_calendar_id
                    or default_calendar
                )
            start = calendar.his_day_start_hour or 0
            punch.work_date = previous if local.hour + local.minute / 60 < start else day

    @api.model
    def _his_own_employees(self):
        return self.env["hr.employee"].sudo().with_context(active_test=False).search([("user_id", "=", self.env.uid)])

    def _his_check_not_own(self):
        """Nul ne saisit ni ne corrige ses propres pointages (2026-12-16)."""
        if self.env.su:
            return
        own = self._his_own_employees()
        ids = set(own.filtered("his_zk_personnel_id").mapped("his_zk_personnel_id"))
        if any(p.employee_id in own or p.personnel_id in ids for p in self.sudo()):
            raise AccessError(_("You cannot change your own punches: another officer does it."))

    @api.model_create_multi
    def create(self, vals_list):
        punches = super().create(vals_list)
        punches._his_check_not_own()
        return punches

    def write(self, vals):
        self._his_check_not_own()
        res = super().write(vals)
        self._his_check_not_own()  # un pointage passe a son nom
        return res

    def unlink(self):
        self._his_check_not_own()
        return super().unlink()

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
        (heure locale), device, direction (in/out, facultatif). Idempotent.
        Les lignes de qui importe sont laissees : un collegue importe le meme fichier."""
        self.check_access("create")
        Punch = self.sudo()
        tz = his_tz(self.env.company.sudo().resource_calendar_id)
        own_ids = set(self._his_own_employees().mapped("his_zk_personnel_id"))
        parsed, duplicates, invalid, own = {}, 0, 0, 0
        for row in rows:
            pid = str(row.get("personnel_id") or "").strip()
            if pid.endswith(".0"):  # identifiant lu comme nombre dans un XLSX
                pid = pid[:-2]
            stamp = self._his_parse_timestamp(row.get("timestamp"), tz)
            if not pid or not stamp:
                invalid += 1
                continue
            if pid in own_ids:
                own += 1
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
            "own": own,
        }

    def _his_after_import(self):
        """Les presences des jours touches sont refaites ; les jours deja passes
        sont recompares a l'horaire (un import tardif corrige les anomalies)."""
        Anomaly = self.env["his.hr.time.anomaly"]
        start = Anomaly._his_start_date()
        matched = self.filtered(lambda p: p.employee_id and (not start or p.work_date >= start))
        pairs = {(p.employee_id, p.work_date) for p in matched}
        self._his_rebuild_attendances(pairs)
        today = fields.Date.context_today(self)
        for day in sorted({d for _emp, d in pairs if d < today}):
            day_punches = matched.filtered(lambda p, day=day: p.work_date == day)
            # Le jour avait deja des pointages : seuls les salaries touches changent.
            had_data = self.sudo().search_count([("work_date", "=", day), ("id", "not in", self.ids)], limit=1)
            Anomaly._his_match_day(day, day_punches.employee_id if had_data else None)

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
            if len(punches) < 2 or punches[-1].timestamp - punches[0].timestamp < timedelta(
                minutes=HIS_DOUBLE_BADGE_MINUTES
            ):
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
                            mine[0].with_context(his_rebuild=True).write(vals)
                        mine[1:].unlink()
                    else:
                        Attendance.with_context(his_rebuild=True).create(
                            {**vals, "employee_id": employee.id, "his_from_punches": True, "his_work_date": day}
                        )
            except ValidationError:
                # Chevauche un autre jour (horaire de nuit mal regle) : les pointages restent, la RH tranche.
                _logger.warning("Attendance of %s on %s not rebuilt (overlap)", employee.name, day, exc_info=True)
