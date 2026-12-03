from datetime import date

from dateutil.relativedelta import relativedelta
from odoo import api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title

HIS_THRESHOLD_DAY = 8


class HisHrTimeAlert(models.Model):
    _name = "his.hr.time.alert"
    _description = "Attendance Alert"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    kind = fields.Selection(
        [
            ("no_data", "No Turnstile Data"),
            ("unjustified", "Unjustified Absences Over Threshold"),
            ("late", "Late Arrivals Over Threshold"),
            ("public_holidays", "Public Holidays to Enter"),
        ],
        required=True,
        readonly=True,
    )
    employee_id = fields.Many2one("hr.employee", readonly=True, index=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", required=True, readonly=True)
    date = fields.Date(required=True, readonly=True, help="The work day without data, or the month of the counters.")
    value = fields.Float(readonly=True)
    threshold = fields.Float(readonly=True)

    @api.depends("kind", "employee_id", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(
                rec,
                dict(rec._fields["kind"]._description_selection(self.env)).get(rec.kind, ""),
                rec.employee_id,
                rec.date,
            )

    @api.model
    def _his_no_data(self, company, day):
        """Un jour sans aucun pointage importe : une seule alerte, au pointage."""
        if self.sudo().search_count([("kind", "=", "no_data"), ("company_id", "=", company.id), ("date", "=", day)]):
            return
        alert = self.sudo().create({"kind": "no_data", "company_id": company.id, "date": day})
        user = company._his_hr_user("attendance")
        alert.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            summary=user._his_lang_env()._("No turnstile data for %s: import the punches", day),
        )

    @api.model
    def _his_data_arrived(self, company, day):
        """Les pointages du jour sont arrives : l'alerte « pas de donnees » est close."""
        self.sudo().search(
            [("kind", "=", "no_data"), ("company_id", "=", company.id), ("date", "=", day)]
        ).activity_ids.action_feedback(feedback=self.env._("Punches imported."))

    @api.model
    def _cron_his_monthly(self, today=None):
        """Seuils du mois ecoule, a partir du 8 : les justifications du mois
        sont alors tranchees ; repris chaque jour si un passage manque (une
        alerte par mois et par nature). Le 1er decembre : rappel des jours
        feries de l'annee suivante (fetes religieuses mobiles)."""
        today = today or fields.Date.context_today(self)
        if today.day >= HIS_THRESHOLD_DAY:
            self._his_check_thresholds(today - relativedelta(months=1))
        if today.day == 1 and today.month == 12:
            for company in self.env["res.company"].sudo().search([]):
                if self.sudo().search_count(
                    [("kind", "=", "public_holidays"), ("company_id", "=", company.id), ("date", "=", today)]
                ):
                    continue
                admin = company._his_hr_user("admin")
                self.sudo().create(
                    {"kind": "public_holidays", "company_id": company.id, "date": today}
                ).activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=admin.id,
                    summary=admin._his_lang_env()._("Enter the public holidays of %s", today.year + 1),
                )

    @api.model
    def _his_check_thresholds(self, month_day):
        Param = self.env["hr.leave"]
        limits = {
            "unjustified": ("unjustified_days", Param._his_param("threshold_unjustified_days", 0)),
            "late": ("late_count", Param._his_param("threshold_late_count", 0)),
        }
        limits = {kind: lim for kind, lim in limits.items() if lim[1]}
        if not limits:
            return self.browse()
        first = date(month_day.year, month_day.month, 1)
        alerts = self.browse()
        for emp in self.env["hr.employee"].sudo().search([("his_zk_personnel_id", "!=", False)]):
            counters = emp._his_month_counters(first.year, first.month)
            for kind, (key, threshold) in limits.items():
                if counters[key] <= threshold:
                    continue
                if self.sudo().search_count([("kind", "=", kind), ("employee_id", "=", emp.id), ("date", "=", first)]):
                    continue
                alert = self.sudo().create(
                    {
                        "kind": kind,
                        "employee_id": emp.id,
                        "company_id": emp.company_id.id,
                        "date": first,
                        "value": counters[key],
                        "threshold": threshold,
                    }
                )
                for user in emp.parent_id.user_id.filtered("active") | emp.company_id._his_hr_user("admin"):
                    alert.activity_schedule(
                        "mail.mail_activity_data_todo",
                        user_id=user.id,
                        summary=user._his_lang_env()._(
                            "%(name)s is over an attendance threshold in %(month)s",
                            name=emp.name,
                            month=first.strftime("%m/%Y"),
                        ),
                    )
                alerts |= alert
        return alerts
