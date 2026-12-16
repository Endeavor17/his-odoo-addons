from datetime import date, timedelta

import pytz
from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.exceptions import AccessError

HIS_DOUBLE_BADGE_MINUTES = 5


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    his_zk_personnel_id = fields.Char(
        string="ZK Personnel ID",
        groups="hr.group_hr_user",
        copy=False,
        help="The personnel ID of the employee in the ZKTeco turnstiles.",
    )
    his_time_tracked = fields.Boolean(
        related="version_id.his_time_tracked", inherited=True, readonly=False, groups="hr.group_hr_user"
    )

    _his_zk_personnel_id_uniq = models.UniqueIndex(
        "(his_zk_personnel_id, company_id) WHERE his_zk_personnel_id IS NOT NULL",
        "This ZK personnel ID is already used by another employee of the company.",
    )

    def _his_is_attendance_officer(self):
        """L'agent de pointage, ou la Responsable RH qui en a les droits : la direction decide pour eux."""
        self.ensure_one()
        user = self.sudo().user_id
        return bool(user) and user.has_group("his_hr_dossier.group_hr_attendance")

    def _his_check_time_decision(self):
        """Nul ne decide de son pointage ni de ses heures (2026-12-16)."""
        if self.env.su:
            return
        for emp in self:
            if emp.sudo().user_id == self.env.user:
                raise AccessError(_("You cannot decide on your own attendance or overtime: another person does it."))
            if emp._his_is_attendance_officer() and not self.env.user.has_group("his_hr_dossier.group_hr_director"):
                raise AccessError(_("The executive director decides on the attendance and overtime of this officer."))

    def write(self, vals):
        res = super().write(vals)
        if vals.get("his_zk_personnel_id"):
            # Les pointages recus avant que la RH saisisse l'identifiant.
            Punch = self.env["his.hr.punch"].sudo()
            for emp in self:
                orphans = Punch.search([("employee_id", "=", False), ("personnel_id", "=", emp.his_zk_personnel_id)])
                if orphans:
                    orphans.employee_id = emp
                    orphans._his_after_import()
        return res

    def _his_non_accruing_days(self, date_from, date_to):
        """Les absences injustifiees n'ouvrent pas droit au conge annuel."""
        days = super()._his_non_accruing_days(date_from, date_to)
        anomalies = (
            self.env["his.hr.time.anomaly"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", self.id),
                    ("kind", "=", "absence"),
                    ("state", "in", ("unjustified", "refused")),
                    ("work_date", ">=", date_from),
                    ("work_date", "<=", date_to),
                ]
            )
        )
        return days + len(set(anomalies.mapped("work_date")))

    def _his_month_counters(self, year, month):
        """Compteurs du mois : jours d'absence injustifiee, retards (nombre, minutes)."""
        self.ensure_one()
        first = date(year, month, 1)
        last = first + relativedelta(months=1, days=-1)
        anomalies = (
            self.env["his.hr.time.anomaly"]
            .sudo()
            .search([("employee_id", "=", self.id), ("work_date", ">=", first), ("work_date", "<=", last)])
        )
        unjustified = anomalies.filtered(lambda a: a.kind == "absence" and a.state in ("unjustified", "refused"))
        late = anomalies.filtered(lambda a: a.kind == "late" and a.state != "accepted")
        return {
            "unjustified_days": len(set(unjustified.mapped("work_date"))),
            "late_count": len(late),
            "late_minutes": sum(late.mapped("minutes")),
        }

    @api.model
    def _his_time_tracked_on(self, day):
        """Salaries compares a l'horaire ce jour-la : un identifiant ZK, suivis,
        sous contrat."""
        result = self.browse()
        for emp in self.sudo().search([("his_zk_personnel_id", "!=", False)]):
            version = emp._get_version(day)
            if not version.his_time_tracked:
                continue
            if (version.contract_date_start and version.contract_date_start > day) or (
                version.contract_date_end and version.contract_date_end < day
            ):
                continue
            result |= emp
        return result

    def _his_day_anomalies_vals(self, work_date):
        self.ensure_one()
        Anomaly = self.env["his.hr.time.anomaly"]
        expected, window = Anomaly._his_expected_intervals(self, work_date)
        if not expected:
            return []
        _tz, start, end = window
        if end > pytz.utc.localize(fields.Datetime.now()):
            return None  # journee (de nuit) pas encore finie
        stamps = (
            self.env["his.hr.punch"]
            .sudo()
            .search([("employee_id", "=", self.id), ("work_date", "=", work_date)])
            .mapped("timestamp")
        )
        # Une presence saisie par la RH compte comme pointee.
        for att in (
            self.env["hr.attendance"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", self.id),
                    ("his_from_punches", "=", False),
                    ("check_in", ">=", _his_utc(start)),
                    ("check_in", "<", _his_utc(end)),
                ]
            )
        ):
            stamps += [att.check_in] + ([att.check_out] if att.check_out else [])
        stamps.sort()
        items = list(expected)
        exp_start, exp_end = _his_utc(items[0][0]), _his_utc(items[-1][1])
        base = {"employee_id": self.id, "work_date": work_date, "expected_start": exp_start, "expected_end": exp_end}
        if not stamps:
            minutes = sum((stop - begin).total_seconds() for begin, stop, _rec in expected) // 60
            return [{**base, "kind": "absence", "minutes": int(minutes), "first_punch": False, "last_punch": False}]
        base.update(first_punch=stamps[0], last_punch=stamps[-1])
        # Deux passages a quelques minutes (badge passe deux fois) : un seul pointage.
        if len(stamps) == 1 or stamps[-1] - stamps[0] < timedelta(minutes=HIS_DOUBLE_BADGE_MINUTES):
            return [{**base, "kind": "missing_punch", "minutes": 0}]
        tolerance = Anomaly._his_tolerance()
        result = []
        if stamps[0] > exp_start + tolerance:
            result.append({**base, "kind": "late", "minutes": int((stamps[0] - exp_start).total_seconds() // 60)})
        if stamps[-1] < exp_end - tolerance:
            result.append({**base, "kind": "early", "minutes": int((exp_end - stamps[-1]).total_seconds() // 60)})
        return result


def _his_utc(dt):
    return dt.astimezone(pytz.utc).replace(tzinfo=None)
