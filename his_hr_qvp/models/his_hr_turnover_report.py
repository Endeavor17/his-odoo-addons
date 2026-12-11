import base64
import logging
from datetime import date

from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.common import param
from odoo.exceptions import AccessError, UserError

DIMENSIONS = [
    ("reason", "Departure Reason"),
    ("exit_reason", "Main Exit Reason"),
    ("department", "Department"),
    ("manager", "Manager"),
    ("band", "Seniority"),
    ("year", "Year"),
]
GONE = ("effective", "closed")
_logger = logging.getLogger(__name__)


def _quarter_start(year, quarter):
    return date(year, 3 * (quarter - 1) + 1, 1)


class HisHrTurnoverReport(models.Model):
    """Rapport trimestriel de turnover (W2-10 Δ4, Rec. 44) : une photo figee,
    pour que les chiffres ne bougent plus apres la lecture du directeur."""

    _name = "his.hr.turnover.report"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Quarterly Turnover Report"
    _order = "year desc, quarter desc"

    company_id = fields.Many2one("res.company", required=True, readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    year = fields.Integer(required=True, readonly=True)
    quarter = fields.Integer(required=True, readonly=True)
    date_start = fields.Date(readonly=True)
    date_end = fields.Date(readonly=True)
    headcount_start = fields.Integer(readonly=True)
    headcount_end = fields.Integer(readonly=True)
    headcount_avg = fields.Float(string="Average Headcount", readonly=True)
    departures = fields.Integer(readonly=True)
    rate = fields.Float(string="Turnover Rate (%)", readonly=True)
    factor_missing = fields.Boolean(string="Replacement Factor Not Set", readonly=True)
    undated_count = fields.Integer(
        string="Employees Without Contract Start",
        readonly=True,
        help="Not counted in the headcount: without a first contract date, the rate is not reliable.",
    )
    total_cost = fields.Monetary(readonly=True)
    line_ids = fields.One2many("his.hr.turnover.line", "report_id", readonly=True)
    cost_ids = fields.One2many("his.hr.turnover.cost", "report_id", readonly=True)
    action_ids = fields.One2many("his.hr.turnover.action", "report_id", string="Analysis and Actions")
    analysis = fields.Html()

    _company_quarter_uniq = models.Constraint(
        "unique(company_id, year, quarter)", "One turnover report per company and quarter."
    )

    @api.depends("year", "quarter")
    def _compute_display_name(self):
        for report in self:
            report.display_name = _("Turnover Q%(q)s %(y)s", q=report.quarter, y=report.year)

    def write(self, vals):
        if not self.env.su and set(vals) - {"analysis", "action_ids", "message_main_attachment_id"}:
            raise UserError(_("The figures of a turnover report are a snapshot: they never change."))
        return super().write(vals)

    # --- Effectifs ------------------------------------------------------------------

    @api.model
    def _his_present(self, company, day):
        """Salaries presents ce jour : entres (premier contrat) avant ou ce jour,
        sans depart effectif avant ce jour."""
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        gone = {
            d.employee_id: d.effective_date
            for d in self.env["his.hr.departure"]
            .sudo()
            .search([("state", "in", GONE), ("employee_id.company_id", "=", company.id)])
        }
        present = Employee.browse()
        # Vacataires (enseignants a l'heure) hors effectif du personnel, comme dans Metabase.
        for emp in Employee.search([("company_id", "=", company.id), ("his_is_vacataire", "=", False)]):
            first = emp._get_first_contract_date()
            # Archive sans depart enregistre : parti a une date inconnue, plus compte (relecture M2).
            if not emp.active and emp not in gone:
                continue
            if first and first <= day and not (emp in gone and gone[emp] < day):
                present |= emp
        return present

    @api.model
    def _his_bands(self):
        raw = param(self.env, "turnover_bands", "1,3,5")
        return sorted(int(x) for x in str(raw).split(",") if x.strip().isdigit())

    @api.model
    def _his_band(self, emp, day):
        first = emp._get_first_contract_date()
        years = relativedelta(day, first).years if first else 0
        bands = self._his_bands()
        lower = 0
        for limit in bands:
            if years < limit:
                return _("%(a)s-%(b)s years", a=lower, b=limit) if lower else _("Under %s year(s)", limit)
            lower = limit
        return _("Over %s years", lower)

    # --- Production -------------------------------------------------------------------

    @api.model
    def _his_generate(self, company, year, quarter):
        existing = self.sudo().search([("company_id", "=", company.id), ("year", "=", year), ("quarter", "=", quarter)])
        if existing:
            return existing
        start = _quarter_start(year, quarter)
        end = start + relativedelta(months=3, days=-1)
        at_start, at_end = self._his_present(company, start), self._his_present(company, end)
        gone = (
            self.env["his.hr.departure"]
            .sudo()
            .search(
                [
                    ("state", "in", GONE),
                    ("employee_id.company_id", "=", company.id),
                    ("employee_id.his_is_vacataire", "=", False),
                    ("effective_date", ">=", start),
                    ("effective_date", "<=", end),
                ]
            )
        )
        avg = (len(at_start) + len(at_end)) / 2
        lines = self._his_lines(gone, at_start, at_end, start, end)
        if quarter == 4:
            year_start, year_end = date(year, 1, 1), date(year, 12, 31)
            year_gone = (
                self.env["his.hr.departure"]
                .sudo()
                .search(
                    [
                        ("state", "in", GONE),
                        ("employee_id.company_id", "=", company.id),
                        ("employee_id.his_is_vacataire", "=", False),
                        ("effective_date", ">=", year_start),
                        ("effective_date", "<=", year_end),
                    ]
                )
            )
            year_avg = (len(self._his_present(company, year_start)) + len(self._his_present(company, year_end))) / 2
            lines.append(self._his_line("year", str(year), len(year_gone), year_avg))
        factor = self._his_factor()
        costs = [self._his_cost(dep, factor) for dep in gone]
        report = self.sudo().create(
            {
                "company_id": company.id,
                "year": year,
                "quarter": quarter,
                "date_start": start,
                "date_end": end,
                "headcount_start": len(at_start),
                "headcount_end": len(at_end),
                "headcount_avg": avg,
                "departures": len(gone),
                "rate": round(len(gone) / avg * 100, 2) if avg else 0,
                "factor_missing": factor is None,
                "undated_count": len(
                    self.env["hr.employee"]
                    .sudo()
                    .search([("company_id", "=", company.id), ("his_is_vacataire", "=", False)])
                    .filtered(lambda e: not e._get_first_contract_date())
                ),
                "total_cost": sum(c["total"] for c in costs),
                "line_ids": [(0, 0, vals) for vals in lines],
                "cost_ids": [(0, 0, vals) for vals in costs],
            }
        )
        report._his_send()
        return report

    @api.model
    def _his_line(self, dimension, label, departures, headcount=None):
        return {
            "dimension": dimension,
            "label": label,
            "departures": departures,
            "headcount": headcount or 0,
            "rate": round(departures / headcount * 100, 2) if headcount else 0,
        }

    @api.model
    def _his_lines(self, gone, at_start, at_end, start, end):
        lines = []
        reasons = dict(self.env["his.hr.departure"]._fields["reason"]._description_selection(self.env))
        for reason, deps in gone.grouped("reason").items():
            lines.append(self._his_line("reason", reasons.get(reason, reason), len(deps)))
        for exit_reason, deps in gone.grouped("exit_reason_id").items():
            lines.append(self._his_line("exit_reason", exit_reason.name or _("Not recorded"), len(deps)))
        # Taux par departement, responsable et anciennete : departs du groupe / effectif moyen du groupe.
        no_department, no_manager = _("No department"), _("No manager")
        keys = {
            "department": lambda emp, day: emp._get_version(day).department_id.name or no_department,
            "manager": lambda emp, day: emp.parent_id.name or no_manager,
            "band": self._his_band,
        }
        for dimension, key in keys.items():
            counts = {}
            for dep in gone:
                label = key(dep.employee_id, dep.effective_date)
                counts[label] = counts.get(label, 0) + 1
            for label, departures in sorted(counts.items()):
                head_start = len(at_start.filtered(lambda e, lb=label, k=key: k(e, start) == lb))
                head_end = len(at_end.filtered(lambda e, lb=label, k=key: k(e, end) == lb))
                lines.append(self._his_line(dimension, label, departures, (head_start + head_end) / 2))
        return lines

    @api.model
    def _his_factor(self):
        raw = self.env["ir.config_parameter"].sudo().get_param("his_hr.turnover_replacement_factor")
        try:
            return float(str(raw).replace(",", ".")) if raw not in (None, False, "") else None
        except ValueError:
            return None

    @api.model
    def _his_cost(self, departure, factor):
        emp, day = departure.employee_id, departure.effective_date
        regs = (
            self.env["event.registration"]
            .sudo()
            .search(
                [
                    ("his_employee_id", "=", emp.id),
                    ("event_id.date_end", ">=", fields.Datetime.to_datetime(day - relativedelta(months=24))),
                    ("event_id.date_end", "<=", fields.Datetime.to_datetime(day + relativedelta(days=1))),
                ]
            )
        )
        training = sum(regs.mapped("his_cost_share"))
        hirings = self.env["his.hr.hiring"].sudo().search([("his_replaced_employee_id", "=", emp.id)])
        recruitment = sum(hirings.mapped("his_recruitment_cost"))
        replacement = emp._get_version(day).wage * factor if factor is not None else 0
        return {
            "departure_id": departure.id,
            "employee_id": emp.id,
            "training_cost": training,
            "recruitment_cost": recruitment,
            "replacement_estimate": replacement,
            "total": training + recruitment + replacement,
        }

    def _his_send(self):
        """PDF joint, tache et message a la Responsable RH et au directeur."""
        report_action = self.env.ref("his_hr_qvp.report_turnover")
        for report in self.sudo():
            pdf, _fmt = self.env["ir.actions.report"].sudo()._render_qweb_pdf(report_action, report.ids)
            attachment = (
                self.env["ir.attachment"]
                .sudo()
                .create(
                    {
                        "name": "%s.pdf" % report.display_name,
                        "datas": base64.b64encode(pdf),
                        "res_model": report._name,
                        "res_id": report.id,
                        "mimetype": "application/pdf",
                    }
                )
            )
            users = report.company_id._his_hr_user("head") | report.company_id._his_hr_user("director")
            for user in users:
                lang = user._his_lang_env()
                report.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=lang._("Read the turnover report %s", report.display_name),
                    user_id=user.id,
                )
            report.message_notify(
                partner_ids=users.partner_id.ids,
                subject=report.display_name,
                body=_("The quarterly turnover report is attached."),
                attachment_ids=attachment.ids,
            )
            talent = report.company_id._his_hr_user("talent")
            report.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=talent._his_lang_env()._("Write the analysis and actions of %s", report.display_name),
                user_id=talent.id,
            )

    @api.model
    def _his_cron_generate(self, today):
        """Le premier mois d'un trimestre : le rapport du trimestre precedent, s'il manque.
        Une societe en echec (PDF) n'empeche pas les autres et est reessayee le lendemain ;
        une societe sans salarie n'a pas de rapport (relecture I3)."""
        current = _quarter_start(today.year, (today.month - 1) // 3 + 1)
        if today >= current + relativedelta(months=1):
            return
        previous = current - relativedelta(months=3)
        quarter = (previous.month - 1) // 3 + 1
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        for company in self.env["res.company"].sudo().search([]):
            if not Employee.search_count([("company_id", "=", company.id)], limit=1):
                continue
            try:
                with self.env.cr.savepoint():
                    self._his_generate(company, previous.year, quarter)
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Turnover report of %s failed", company.name)

    @api.model
    def action_his_generate(self, year, quarter):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition or the HR manager generates a turnover report."))
        if quarter not in (1, 2, 3, 4) or _quarter_start(year, quarter) + relativedelta(months=3) > fields.Date.today():
            raise UserError(_("Choose a quarter that has ended."))
        return self._his_generate(self.env.company, year, quarter)


class HisHrTurnoverLine(models.Model):
    _name = "his.hr.turnover.line"
    _description = "Turnover Figure"
    _order = "dimension, label"

    report_id = fields.Many2one("his.hr.turnover.report", required=True, ondelete="cascade", index=True)
    dimension = fields.Selection(DIMENSIONS, required=True)
    label = fields.Char()
    departures = fields.Integer()
    headcount = fields.Float(string="Average Headcount")
    rate = fields.Float(string="Rate (%)")


class HisHrTurnoverCost(models.Model):
    _name = "his.hr.turnover.cost"
    _description = "Departure Cost"

    report_id = fields.Many2one("his.hr.turnover.report", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="report_id.currency_id")
    departure_id = fields.Many2one("his.hr.departure")
    employee_id = fields.Many2one("hr.employee")
    training_cost = fields.Monetary(string="Training Received")
    recruitment_cost = fields.Monetary(string="Replacement Recruitment")
    replacement_estimate = fields.Monetary()
    total = fields.Monetary()


class HisHrTurnoverAction(models.Model):
    """Une action proposee par Talent ; le directeur l'accepte ou la refuse ;
    acceptee, elle entre au plan trimestriel suivi par la Responsable RH."""

    _name = "his.hr.turnover.action"
    _description = "Turnover Action"
    _order = "report_id desc, id"

    report_id = fields.Many2one("his.hr.turnover.report", required=True, ondelete="cascade", index=True)
    description = fields.Char(required=True)
    owner_id = fields.Many2one("res.users", string="Owner", required=True)
    due_date = fields.Date()
    employee_id = fields.Many2one("hr.employee")
    state = fields.Selection(
        [("proposed", "Proposed"), ("accepted", "Accepted"), ("rejected", "Rejected"), ("done", "Done")],
        default="proposed",
        required=True,
        readonly=True,
    )
    development_action_id = fields.Many2one("his.hr.development.action", readonly=True)

    def write(self, vals):
        if not self.env.su and ("state" in vals or self.filtered(lambda a: a.state != "proposed")):
            raise UserError(_("An action changes once proposed only through its buttons."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_proposed(self):
        if not self.env.su and self.filtered(lambda a: a.state != "proposed"):
            raise UserError(_("Only a proposed action can be deleted."))

    def _his_check_director(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_director")):
            raise AccessError(_("Only the Executive Director accepts or rejects the quarterly actions."))

    def action_accept(self):
        self._his_check_director()
        for action in self.sudo().filtered(lambda a: a.state == "proposed"):
            vals = {"state": "accepted"}
            if action.employee_id:
                vals["development_action_id"] = (
                    self.env["his.hr.development.action"]
                    .sudo()
                    .create(
                        {
                            "employee_id": action.employee_id.id,
                            "kind": "other",
                            "name": action.description,
                            "owner_id": action.owner_id.id,
                            "due_date": action.due_date,
                            "origin": "quarterly",
                        }
                    )
                    .id
                )
            action.write(vals)

    def action_reject(self):
        self._his_check_director()
        self.sudo().filtered(lambda a: a.state == "proposed").write({"state": "rejected"})

    def action_done(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Talent Acquisition or the HR manager marks an action done."))
        self.sudo().filtered(lambda a: a.state == "accepted").write({"state": "done"})


class HisHrTurnoverGenerate(models.TransientModel):
    _name = "his.hr.turnover.generate"
    _description = "Generate a Turnover Report"

    year = fields.Integer(required=True, default=lambda self: fields.Date.today().year)
    quarter = fields.Selection([("1", "Q1"), ("2", "Q2"), ("3", "Q3"), ("4", "Q4")], required=True)

    def action_confirm(self):
        report = self.env["his.hr.turnover.report"].action_his_generate(self.year, int(self.quarter))
        return {"type": "ir.actions.act_window", "res_model": report._name, "res_id": report.id, "view_mode": "form"}
