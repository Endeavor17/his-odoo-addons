from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, UserError, ValidationError


class HisHrOvertimeRequest(models.Model):
    _name = "his.hr.overtime.request"
    _description = "Overtime Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    date = fields.Date(required=True, index=True, tracking=True)
    hours = fields.Float(string="Planned Hours", required=True, tracking=True)
    kind = fields.Selection(
        [("planned", "Planned in Advance"), ("emergency", "Emergency")],
        required=True,
        default="planned",
        help="Emergency: work nobody could approve in advance, recorded after the fact.",
    )
    reason = fields.Text(required=True)
    state = fields.Selection(
        [("waiting", "Waiting for HR Manager"), ("approved", "Approved"), ("refused", "Refused")],
        readonly=True,
        tracking=True,
        index=True,
    )
    requested_by_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)

    _his_hours_positive = models.Constraint("CHECK(hours > 0)", "Planned hours must be positive.")

    @api.depends("employee_id", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(rec, self.env._("Overtime"), rec.employee_id, rec.date)

    @api.constrains("date", "kind")
    def _check_his_dates(self):
        today = fields.Date.context_today(self)
        days = self.env["hr.leave"]._his_param("anomaly_response_days", 2)
        for request in self:
            if request.kind == "planned" and request.date < today:
                raise ValidationError(
                    _("Overtime planned in advance cannot be in the past: record it as an emergency.")
                )
            if request.kind == "emergency":
                if request.date > today:
                    raise ValidationError(_("An emergency is recorded after the fact."))
                # shortcut: delai en jours calendaires (le delai de reponse est en jours ouvres) ; a aligner si la RH le demande.
                if request.date < today - timedelta(days=days):
                    raise ValidationError(
                        _("An emergency must be recorded within %(days)s days of the work.", days=days)
                    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.pop("state", None)
            vals["requested_by_id"] = self.env.uid
        requests = super().create(vals_list)
        threshold = self.env["hr.leave"]._his_param("overtime_hr_threshold_hours", 0)
        for request in requests.sudo():
            if threshold and request._his_month_hours() > threshold:
                request.state = "waiting"
                head = request.employee_id.company_id._his_hr_user("head")
                request.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=head.id,
                    date_deadline=fields.Date.context_today(self) + timedelta(days=2),
                    summary=head._his_lang_env()._(
                        "Overtime above %(hours)s h this month for %(name)s: approve or refuse",
                        hours=threshold,
                        name=request.employee_id.name,
                    ),
                )
            else:
                request.state = "approved"
        requests.filtered(lambda r: r.state == "approved")._his_apply()
        return requests

    def write(self, vals):
        if not self.env.su:
            if {"state", "requested_by_id"} & vals.keys():
                raise AccessError(_("Use the Approve and Refuse buttons."))
            # Une demande decidee ne se modifie plus par la responsable : elle
            # approuverait apres coup des heures (ou les siennes) sans controle.
            if (
                {"employee_id", "date", "hours", "kind"} & vals.keys()
                and self.filtered("state")
                and not self._his_is_officer()
            ):
                raise AccessError(_("A decided request cannot be changed: make a new one."))
        res = super().write(vals)
        if {"date", "hours", "employee_id"} & vals.keys():
            self.filtered(lambda r: r.state == "approved")._his_apply()
        return res

    def _his_is_officer(self):
        user = self.env.user
        return user.has_group("his_hr_dossier.group_hr_attendance") or user.has_group("his_hr_dossier.group_hr_admin")

    def _his_month_hours(self):
        self.ensure_one()
        first = date(self.date.year, self.date.month, 1)
        last = first + relativedelta(months=1, days=-1)
        return (
            sum(
                self.sudo()
                .search(
                    [
                        ("employee_id", "=", self.employee_id.id),
                        ("date", ">=", first),
                        ("date", "<=", last),
                        ("state", "in", ("waiting", "approved")),
                        ("id", "!=", self.id),
                    ]
                )
                .mapped("hours")
            )
            + self.hours
        )

    def _his_apply(self):
        Line = self.env["hr.attendance.overtime.line"].sudo()
        for request in self:
            monday = request.date - timedelta(days=request.date.weekday())
            Line.search(
                [
                    ("employee_id", "=", request.employee_id.id),
                    ("date", ">=", monday),
                    ("date", "<=", monday + timedelta(days=6)),
                ]
            )._his_apply_preapproval()

    def _his_check_head(self):
        if not self.env.user.has_group("his_hr_dossier.group_hr_head"):
            raise AccessError(_("Only the HR Manager decides on overtime above the monthly threshold."))
        if self.filtered(lambda r: r.state != "waiting"):
            raise UserError(_("Only requests waiting for the HR Manager can be decided."))

    def action_his_approve(self):
        self._his_check_head()
        self.sudo().write({"state": "approved"})
        self.sudo().activity_ids.unlink()
        self._his_apply()

    def action_his_refuse(self):
        self._his_check_head()
        self.sudo().write({"state": "refused"})
        self.sudo().activity_ids.unlink()
