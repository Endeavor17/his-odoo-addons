from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, ValidationError


class HisHrShiftChange(models.Model):
    _name = "his.hr.shift.change"
    _description = "Shift Change"
    _inherit = ["mail.thread"]
    _order = "date_from desc, id desc"

    kind = fields.Selection(
        [("schedule", "Another Schedule"), ("swap", "Swap With a Colleague")],
        required=True,
        default="schedule",
        tracking=True,
    )
    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    other_employee_id = fields.Many2one("hr.employee", string="Swapped With", index=True, tracking=True)
    calendar_id = fields.Many2one("resource.calendar", string="Schedule", tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    date_from = fields.Date(required=True, tracking=True)
    date_to = fields.Date(required=True, tracking=True)
    reason = fields.Text()

    @api.depends("employee_id", "date_from")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(rec, self.env._("Shift Change"), rec.employee_id, rec.date_from)

    @api.constrains("kind", "employee_id", "other_employee_id", "calendar_id", "date_from", "date_to")
    def _check_his_shift_change(self):
        for change in self:
            if change.date_to < change.date_from:
                raise ValidationError(_("The end date is before the start date."))
            if change.kind == "schedule" and not change.calendar_id:
                raise ValidationError(_("Choose the schedule worked on those dates."))
            if change.kind == "swap" and (
                not change.other_employee_id or change.other_employee_id == change.employee_id
            ):
                raise ValidationError(_("Choose the colleague the shift is swapped with."))

    @api.constrains("date_from")
    def _check_his_deadline(self):
        today = fields.Date.context_today(self)
        days = self.env["hr.leave"]._his_param("anomaly_response_days", 2)
        for change in self:
            # shortcut: delai en jours calendaires, comme les urgences ; a aligner si la RH le demande.
            if change.date_from < today - timedelta(days=days):
                raise ValidationError(
                    _("A shift change is recorded at the latest %(days)s days after the work.", days=days)
                )

    @api.model
    def _his_calendar_for(self, employee, day):
        """L'horaire a appliquer ce jour-la si un changement le remplace."""
        change = self.sudo().search(
            [
                ("date_from", "<=", day),
                ("date_to", ">=", day),
                "|",
                ("employee_id", "=", employee.id),
                ("other_employee_id", "=", employee.id),
            ],
            order="id desc",
            limit=1,
        )
        if not change:
            return self.env["resource.calendar"]
        if change.kind == "schedule":
            return change.calendar_id if change.employee_id == employee else self.env["resource.calendar"]
        other = change.other_employee_id if change.employee_id == employee else change.employee_id
        return other._get_version(day).resource_calendar_id or other.resource_calendar_id

    def _his_rematch(self, before=None):
        """Les pointages sont redates (un poste de nuit change le jour de
        travail), les presences refaites, puis les jours deja passes, ou deja
        compares, recompares."""
        today = fields.Date.context_today(self)
        Anomaly = self.env["his.hr.time.anomaly"].sudo()
        Punch = self.env["his.hr.punch"].sudo()
        spans = [(c.employee_id | c.other_employee_id, c.date_from, c.date_to) for c in self.sudo()] + (before or [])
        for employees, first, last in spans:
            punches = Punch.search(
                [
                    ("employee_id", "in", employees.ids),
                    ("work_date", ">=", first - timedelta(days=1)),
                    ("work_date", "<=", last + timedelta(days=1)),
                ]
            )
            old_pairs = {(p.employee_id, p.work_date) for p in punches}
            self.env.add_to_compute(Punch._fields["work_date"], punches)
            punches.flush_recordset(["work_date"])
            Punch._his_rebuild_attendances(old_pairs | {(p.employee_id, p.work_date) for p in punches})
            matched = set(
                Anomaly.search(
                    [("employee_id", "in", employees.ids), ("work_date", ">=", first), ("work_date", "<=", last)]
                ).mapped("work_date")
            )
            day = first
            while day <= last:
                if day < today or day in matched:
                    Anomaly._his_match_day(day, employees)
                day += timedelta(days=1)

    def _his_check_not_own(self):
        """Changer son propre poste effacerait son retard : un autre le fait (2026-12-16)."""
        people = self.sudo().employee_id | self.sudo().other_employee_id
        if not self.env.su and self.env.user in people.user_id:
            raise AccessError(_("You cannot change your own shift: another officer or your manager does it."))

    @api.model_create_multi
    def create(self, vals_list):
        changes = super().create(vals_list)
        changes._his_check_not_own()
        changes._his_rematch()
        return changes

    def write(self, vals):
        self._his_check_not_own()
        before = [(c.employee_id | c.other_employee_id, c.date_from, c.date_to) for c in self.sudo()]
        res = super().write(vals)
        self._his_check_not_own()
        self._his_rematch(before)
        return res

    def unlink(self):
        self._his_check_not_own()
        before = [(c.employee_id | c.other_employee_id, c.date_from, c.date_to) for c in self.sudo()]
        res = super().unlink()
        self.browse()._his_rematch(before)
        return res
