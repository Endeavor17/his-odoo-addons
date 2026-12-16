from datetime import datetime, time, timedelta

import pytz
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date
from odoo.tools.intervals import Intervals

from .his_hr_punch import his_tz

# La direction decide pour l'agent de pointage : elle lit alors son explication (regle d'acces).
DETAIL_READERS = "his_hr_dossier.group_hr_attendance,his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_director"

KINDS = [
    ("absence", "Absence"),
    ("late", "Late Arrival"),
    ("early", "Early Departure"),
    ("missing_punch", "Missing Punch"),
]


def _utc(dt):
    return dt.astimezone(pytz.utc).replace(tzinfo=None)


class HisHrTimeAnomaly(models.Model):
    _name = "his.hr.time.anomaly"
    _description = "Attendance Anomaly"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "work_date desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, readonly=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    work_date = fields.Date(string="Work Day", required=True, readonly=True, index=True)
    kind = fields.Selection(KINDS, required=True, readonly=True)
    minutes = fields.Integer(readonly=True, help="Late or early minutes; for an absence, the minutes expected.")
    expected_start = fields.Datetime(readonly=True)
    expected_end = fields.Datetime(readonly=True)
    first_punch = fields.Datetime(readonly=True)
    last_punch = fields.Datetime(readonly=True)
    state = fields.Selection(
        [
            ("open", "To Justify"),
            ("justified", "Justified"),
            ("accepted", "Accepted"),
            ("refused", "Refused"),
            ("unjustified", "Unjustified"),
        ],
        default="open",
        required=True,
        readonly=True,
        tracking=True,
        index=True,
    )
    deadline = fields.Datetime(string="Answer Before", readonly=True)
    reason_id = fields.Many2one("his.hr.absence.reason", string="Reason", readonly=True, tracking=True)
    paid = fields.Boolean(related="reason_id.paid")
    # Le detail peut etre medical : jamais pour la responsable (spec 6.2).
    note = fields.Text(string="Explanation", readonly=True, groups=DETAIL_READERS)
    justification_file = fields.Binary(
        string="Supporting Document",
        attachment=True,
        readonly=True,
        groups=DETAIL_READERS,
    )
    justification_filename = fields.Char(readonly=True, groups=DETAIL_READERS)
    justified_by_id = fields.Many2one("res.users", readonly=True)
    decision_note = fields.Text(string="Refusal Reason", tracking=True)

    def write(self, vals):
        if not self.env.su and any(f != "decision_note" and not f.startswith(("message_", "activity_")) for f in vals):
            raise AccessError(_("An attendance anomaly changes through its buttons only."))
        return super().write(vals)

    @api.depends("employee_id", "kind", "work_date")
    def _compute_display_name(self):
        # Libelle et date dans la langue du lecteur (le titre etait fige en anglais).
        labels = dict(self._fields["kind"]._description_selection(self.env))
        for anomaly in self:
            anomaly.display_name = "%s - %s - %s" % (
                labels.get(anomaly.kind, ""),
                anomaly.sudo().employee_id.name or "",
                format_date(self.env, anomaly.work_date) if anomaly.work_date else "",
            )

    @api.model
    def _his_param(self, key, default):
        return self.env["hr.leave"]._his_param(key, default)

    @api.model
    def _his_notify_on(self):
        return self.env["ir.config_parameter"].sudo().get_param("his_hr.anomaly_notify", "False") in ("True", "1")

    # --- Rapprochement quotidien ------------------------------------------------

    @api.model
    def _his_start_date(self):
        """Premier jour controle (pose a l'installation) : l'historique d'un
        lecteur importe d'un coup ne cree pas d'anomalies d'avant la mise en service."""
        value = self.env["ir.config_parameter"].sudo().get_param("his_hr.matching_start_date")
        return fields.Date.to_date(value) if value else None

    @api.model
    def _cron_his_match_yesterday(self):
        """La veille, et les jours encore dans le delai de reponse : un poste de
        nuit fini apres 6 h, un conge ou un import tardif s'y retrouvent."""
        today = fields.Date.context_today(self)
        days = self._his_param("anomaly_response_days", 2) + 2
        for back in range(days, 0, -1):
            self._his_match_day(today - timedelta(days=back), alert=back == 1)

    @api.model
    def _his_rematch(self, first, last, employees=None):
        """Recontrole des jours passes apres un changement (conge, jour ferie,
        changement d'horaire), sans alerte « pas de donnees »."""
        start = self._his_start_date()
        day = max(first, start) if start else first
        last = min(last, fields.Date.context_today(self) - timedelta(days=1))
        while day <= last:
            self._his_match_day(day, employees, alert=False)
            day += timedelta(days=1)

    @api.model
    def _his_match_day(self, work_date, employees=None, alert=True):
        """Compare un jour de travail a l'horaire. Les anomalies encore ouvertes
        sont recalculees (gardees si toujours vraies, pour ne pas renotifier) ;
        celles deja justifiees ou decidees restent. Sans aucun pointage importe
        ce jour-la pour la societe : aucune anomalie, et une alerte au pointage
        si quelqu'un etait attendu. Une journee pas encore finie attend."""
        start = self._his_start_date()
        if start and work_date < start:
            return self.browse()
        tracked = self.env["hr.employee"]._his_time_tracked_on(work_date)
        if employees is not None:
            tracked &= employees.sudo()
        Anomaly = self.sudo()
        Alert = self.env["his.hr.time.alert"]
        Punch = self.env["his.hr.punch"].sudo()
        existing = Anomaly.search([("employee_id", "in", tracked.ids), ("work_date", "=", work_date)]).grouped(
            "employee_id"
        )
        created = Anomaly.browse()
        for company, emps in tracked.grouped("company_id").items():
            if not Punch.search_count([("work_date", "=", work_date), ("company_id", "=", company.id)], limit=1):
                if alert and any(Anomaly._his_expected_intervals(emp, work_date)[0] for emp in emps):
                    Alert._his_no_data(company, work_date)
                continue
            if employees is None:
                Alert._his_data_arrived(company, work_date)
            for emp in emps:
                found = emp._his_day_anomalies_vals(work_date)
                if found is None:
                    continue
                found = {vals["kind"]: vals for vals in found}
                mine = existing.get(emp, Anomaly)
                # "unjustified" vient du delai, pas d'une decision : un import tardif l'efface aussi.
                decided = mine.filtered(lambda a: a.state not in ("open", "unjustified"))
                for anomaly in mine - decided:
                    vals = found.pop(anomaly.kind, None)
                    if vals is None:
                        anomaly.activity_ids.unlink()
                        anomaly.unlink()
                    else:
                        anomaly.write(vals)
                for kind in decided.mapped("kind"):
                    found.pop(kind, None)
                if found:
                    created |= Anomaly.create(list(found.values()))
        created._his_notify()
        return created

    def _his_window(self, employee, calendar, work_date):
        tz = his_tz(calendar, employee)
        start = tz.localize(datetime.combine(work_date, time.min) + timedelta(hours=calendar.his_day_start_hour or 0))
        return tz, start, start + timedelta(days=1)

    @api.model
    def _his_expected_intervals(self, employee, work_date):
        """Ce que l'horaire attend ce jour-la, conges valides, jours feries et
        arrets declares (en attente de validation) deduits."""
        employee = employee.sudo()
        version = employee._get_version(work_date)
        calendar = self.env["his.hr.shift.change"]._his_calendar_for(employee, work_date) or (
            version.resource_calendar_id or employee.resource_calendar_id
        )
        if not calendar or calendar.flexible_hours:
            return Intervals(), None
        tz, start, end = self._his_window(employee, calendar, work_date)
        resource = employee.resource_id
        expected = calendar._work_intervals_batch(start, end, resources=resource, tz=tz, compute_leaves=False)[
            resource.id
        ]
        # Les conges du salarie sont poses sur SON horaire : lus sans filtre d'horaire (echange de poste).
        leaves = self.env["resource.calendar"]._leave_intervals_batch(start, end, resources=resource, tz=tz)[
            resource.id
        ]
        pending = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", employee.id),
                    ("state", "in", ("confirm", "validate1")),
                    ("holiday_status_id.his_certificate", "=", True),
                    ("date_from", "<", _utc(end)),
                    ("date_to", ">", _utc(start)),
                ]
            )
        )
        declared = Intervals(
            (
                max(start, pytz.utc.localize(lv.date_from).astimezone(tz)),
                min(end, pytz.utc.localize(lv.date_to).astimezone(tz)),
                lv,
            )
            for lv in pending
        )
        return expected - leaves - declared, (tz, start, end)

    def _his_tolerance(self):
        return timedelta(minutes=self._his_param("late_tolerance_minutes", 10))

    # --- Notification et delai de reponse -----------------------------------

    def _his_deadline_from(self, start):
        days = self._his_param("anomaly_response_days", 2)
        calendar = self.employee_id.sudo().resource_calendar_id or self.env.company.resource_calendar_id
        # +1 : le jour en cours compte comme le premier jour ouvre trouve.
        end = calendar.plan_days(days + 1, pytz.utc.localize(start), compute_leaves=True) if calendar else None
        return _utc(end) if end else start + timedelta(days=days)

    def _his_notify(self):
        """Salarie et responsable avertis, avec le delai. Coupe par defaut : un
        mois en parallele de l'Excel avant de prevenir qui que ce soit."""
        if not self or not self._his_notify_on():
            return
        now = fields.Datetime.now()
        for anomaly in self.sudo():
            anomaly.deadline = anomaly._his_deadline_from(now)
            emp = anomaly.employee_id
            for user in (emp.user_id | emp.parent_id.user_id).filtered("active"):
                anomaly.activity_schedule(
                    "mail.mail_activity_data_todo",
                    date_deadline=anomaly.deadline.date(),
                    user_id=user.id,
                    summary=user._his_lang_env()._(
                        "Attendance anomaly of %(name)s on %(day)s: justify it", name=emp.name, day=anomaly.work_date
                    ),
                )

    @api.model
    def _cron_his_deadline(self):
        if not self._his_notify_on():
            return
        late = self.sudo().search(
            [("state", "=", "open"), ("deadline", "!=", False), ("deadline", "<", fields.Datetime.now())]
        )
        late.activity_ids.unlink()
        late.write({"state": "unjustified"})

    # --- Justification et decision ------------------------------------------

    def _his_is_officer(self):
        user = self.env.user
        return user.has_group("his_hr_dossier.group_hr_attendance") or user.has_group("his_hr_dossier.group_hr_admin")

    def action_his_justify(self, reason, note=False, file=False, filename=False):
        """Le salarie justifie ses anomalies ouvertes ; le pointage et la RH
        peuvent aussi justifier a sa place, meme apres le delai."""
        officer = self._his_is_officer()
        for anomaly in self:
            if not officer and anomaly.sudo().employee_id.user_id != self.env.user:
                raise AccessError(_("You can only justify your own attendance anomalies."))
            own = anomaly.sudo().employee_id.user_id == self.env.user
            allowed = ("open", "unjustified") if officer and not own else ("open",)
            if anomaly.state not in allowed:
                raise UserError(_("This anomaly can no longer be justified."))
        self.sudo().write(
            {
                "state": "justified",
                "reason_id": reason.id,
                "note": note,
                "justification_file": file,
                "justification_filename": filename,
                "justified_by_id": self.env.user.id,
            }
        )
        self.sudo().activity_ids.unlink()
        if self._his_notify_on():
            for anomaly in self.sudo():
                role = "director" if anomaly.employee_id._his_is_attendance_officer() else "attendance"
                officer = anomaly.employee_id.company_id._his_hr_user(role)
                anomaly.activity_schedule(
                    "mail.mail_activity_data_todo",
                    date_deadline=fields.Date.context_today(self) + timedelta(days=2),
                    user_id=officer.id,
                    summary=officer._his_lang_env()._(
                        "Justification of %s to accept or refuse", anomaly.employee_id.name
                    ),
                )
        return True

    def action_his_open_justify(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Justify"),
            "res_model": "his.hr.anomaly.justify",
            "view_mode": "form",
            "target": "new",
            "context": {"default_anomaly_ids": self.ids},
        }

    def _his_check_officer(self):
        # La direction passe par la regle suivante : elle ne decide que pour l'agent de pointage.
        director = self.env.user.has_group("his_hr_dossier.group_hr_director") and all(
            emp._his_is_attendance_officer() for emp in self.sudo().employee_id
        )
        if not (self._his_is_officer() or director):
            raise AccessError(_("Only the attendance officer or HR administration decides on a justification."))
        self.employee_id._his_check_time_decision()

    def action_his_accept(self):
        self._his_check_officer()
        if self.filtered(lambda a: a.state not in ("justified", "unjustified")):
            raise UserError(_("Only justified or unjustified anomalies can be accepted."))
        self.sudo().write({"state": "accepted"})
        self.sudo().activity_ids.unlink()

    def action_his_refuse(self):
        self._his_check_officer()
        if self.filtered(lambda a: not a.decision_note):
            raise UserError(_("Write the refusal reason first."))
        if self.filtered(lambda a: a.state != "justified"):
            raise UserError(_("Only justified anomalies can be refused."))
        self.sudo().write({"state": "refused"})
        self.sudo().activity_ids.unlink()
