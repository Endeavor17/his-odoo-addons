from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.common import param
from odoo.exceptions import AccessError, UserError

SIGNALS = [
    ("qvp_red", "QVP in the red"),
    ("intention_low", "Low intention to stay"),
    ("satisfaction_low", "Low manager satisfaction"),
    ("anomalies", "Unjustified attendance anomalies"),
    ("mobility_refused", "Mobility request refused"),
]
SOLUTIONS = [
    ("training", "Training"),
    ("mobility", "Mobility"),
    ("job_change", "Job Change"),
    ("coaching", "Coaching"),
    ("other", "Other"),
]
# Type d'action de developpement pour chaque solution.
ACTION_KIND = {"training": "training", "mobility": "mobility", "job_change": "mobility", "coaching": "coaching"}


class HisHrRetentionCase(models.Model):
    """Un dossier de retention (W2-10 Δ3, Rec. 43) : ouvert par les signaux
    cumules a la cloture QVP, ou a la main par Talent. Sensible."""

    _name = "his.hr.retention.case"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Retention Case"
    _order = "id desc"
    _rec_name = "employee_id"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    origin = fields.Selection(
        [("signals", "Signals"), ("manual", "Manual")], default="manual", required=True, readonly=True
    )
    month = fields.Date(readonly=True, help="QVP month whose signals opened the case.")
    state = fields.Selection(
        [("open", "Open"), ("interviewed", "Interviewed"), ("closed", "Closed")],
        default="open",
        required=True,
        readonly=True,
        tracking=True,
    )
    signal_ids = fields.One2many("his.hr.retention.signal", "case_id", readonly=True)
    interview_date = fields.Date()
    summary = fields.Text(string="Interview Summary")
    solution_ids = fields.One2many("his.hr.retention.solution", "case_id", string="Solutions")

    def write(self, vals):
        # Apres la creation, Talent n'ecrit que l'entretien ; le reste suit les boutons (relecture M3).
        keys = {k for k in vals if not k.startswith(("message_", "activity_"))}
        if not self.env.su and keys - {"interview_date", "summary", "solution_ids"}:
            raise UserError(_("A retention case changes through its buttons."))
        return super().write(vals)

    def _his_check_talent(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition runs retention cases."))

    @api.model_create_multi
    def create(self, vals_list):
        self._his_check_talent()
        cases = super().create(vals_list)
        for case in cases.filtered(lambda c: c.origin == "manual"):
            case._his_open_tasks()
        return cases

    def _his_open_tasks(self):
        """Tache a Talent ; le responsable direct est informe, sans les signaux (Rec. 43)."""
        for case in self.sudo():
            talent = case.company_id._his_hr_user("talent")
            case.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=talent._his_lang_env()._("Retention interview with %s", case.employee_id.name),
                user_id=talent.id,
            )
            manager = case.employee_id.parent_id.user_id
            if manager:
                case.message_notify(
                    partner_ids=manager.partner_id.ids,
                    subject=manager._his_lang_env()._("Retention interview"),
                    body=manager._his_lang_env()._(
                        "Talent Acquisition will meet %s about their situation at HIS.", case.employee_id.name
                    ),
                )

    # --- Signaux a la cloture QVP -------------------------------------------------

    @api.model
    def _his_signals(self, campaign):
        """Compte les signaux du mois par salarie invite ; au seuil, un dossier.
        Sous le seuil rien n'est garde (pas de profilage au-dela du besoin)."""
        env = self.env(su=True)
        needed = param(env, "qvp_signals_needed", 2)
        low = param(env, "qvp_low_satisfaction", 2)
        anomaly_min = param(env, "qvp_anomaly_signal", 3)
        start, end = campaign.month, campaign.close_date
        answers = env["his.hr.qvp.answer"].search([("campaign_id", "=", campaign.id)])
        ratings = env["his.hr.qvp.rating"].search([("campaign_id", "=", campaign.id)])
        cases = self.browse()
        for answer in answers:
            emp = answer.employee_id
            if self.sudo().search_count([("employee_id", "=", emp.id), ("state", "!=", "closed")]):
                continue
            rating = ratings.filtered(lambda r, e=emp: r.employee_id == e)
            anomalies = env["his.hr.time.anomaly"].search_count(
                [
                    ("employee_id", "=", emp.id),
                    ("state", "in", ("unjustified", "refused")),
                    ("work_date", ">=", start),
                    ("work_date", "<=", end),
                ]
            )
            refused = env["his.hr.mobility.request"].search(
                [
                    ("employee_id", "=", emp.id),
                    ("state", "=", "refused"),
                    ("decided_on", ">", end - relativedelta(months=6)),
                ],
                limit=1,
            )
            found = []
            if answer.state == "done" and answer.colour == "red":
                found.append(("qvp_red", "%s %%" % answer.score))
            if answer.state == "done" and 0 < answer.intention <= 2:
                found.append(("intention_low", "%s/5" % answer.intention))
            if rating.score and int(rating.score) <= low:
                found.append(("satisfaction_low", "%s/5" % rating.score))
            if anomalies >= anomaly_min:
                found.append(("anomalies", str(anomalies)))
            if refused:
                found.append(("mobility_refused", fields.Date.to_string(refused.decided_on)))
            if len(found) < needed:
                continue
            case = self.sudo().create(
                {
                    "employee_id": emp.id,
                    "company_id": campaign.company_id.id,
                    "origin": "signals",
                    "month": campaign.month,
                    "signal_ids": [(0, 0, {"kind": kind, "detail": detail}) for kind, detail in found],
                }
            )
            case._his_open_tasks()
            cases |= case
        return cases

    # --- Entretien et suite ------------------------------------------------------------

    def action_record_interview(self):
        """Chaque solution retenue devient une action du plan de developpement ;
        une mobilite ou un changement de poste ouvre aussi un brouillon de demande."""
        self._his_check_talent()
        for case in self.sudo().filtered(lambda c: c.state == "open"):
            if not case.interview_date or not (case.summary or "").strip() or not case.solution_ids:
                raise UserError(_("Record the interview date, its summary and at least one solution."))
            talent = case.company_id._his_hr_user("talent")
            for sol in case.solution_ids:
                action = (
                    self.env["his.hr.development.action"]
                    .sudo()
                    .create(
                        {
                            "employee_id": case.employee_id.id,
                            "kind": ACTION_KIND.get(sol.kind, "other"),
                            "name": sol.description,
                            "theme_id": sol.theme_id.id,
                            "due_date": sol.due_date,
                            "owner_id": talent.id,
                            "origin": "retention",
                        }
                    )
                )
                vals = {"development_action_id": action.id}
                if sol.kind in ("mobility", "job_change"):
                    vals["mobility_request_id"] = (
                        self.env["his.hr.mobility.request"]
                        .sudo()
                        .create(
                            {
                                "employee_id": case.employee_id.id,
                                "kind": "transfer" if sol.kind == "mobility" else "job_change",
                                "origin": "retention",
                                "requester_id": talent.id,
                                "motivation": sol.description,
                            }
                        )
                        .id
                    )
                sol.write(vals)
            case.state = "interviewed"
            case.activity_ids.action_feedback()
            head = case.company_id._his_hr_user("head")
            case.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=head._his_lang_env()._("Follow the retention actions for %s", case.employee_id.name),
                user_id=head.id,
            )

    def action_close(self):
        self._his_check_talent()
        for case in self.sudo().filtered(lambda c: c.state != "closed"):
            if case.solution_ids.development_action_id.filtered(lambda a: a.state == "open"):
                raise UserError(_("Some retention actions of %s are still open.", case.employee_id.name))
            case.state = "closed"
            case.activity_ids.action_feedback()


class HisHrRetentionSignal(models.Model):
    _name = "his.hr.retention.signal"
    _description = "Retention Signal"

    case_id = fields.Many2one("his.hr.retention.case", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(SIGNALS, required=True)
    detail = fields.Char()


class HisHrRetentionSolution(models.Model):
    _name = "his.hr.retention.solution"
    _description = "Retention Solution"

    case_id = fields.Many2one("his.hr.retention.case", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(SOLUTIONS, required=True, default="training")
    description = fields.Char(required=True)
    theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    due_date = fields.Date()
    development_action_id = fields.Many2one("his.hr.development.action", readonly=True)
    mobility_request_id = fields.Many2one("his.hr.mobility.request", readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any({"development_action_id", "mobility_request_id"} & set(v) for v in vals_list):
            raise UserError(_("The follow-up of a solution is created by the interview."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and {"development_action_id", "mobility_request_id", "case_id"} & set(vals):
            raise UserError(_("The follow-up of a solution is created by the interview."))
        return super().write(vals)
