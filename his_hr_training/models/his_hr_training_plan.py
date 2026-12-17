from datetime import datetime, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import param

DECISION_DAYS = 3
QUARTER_STARTS = (1, 4, 7, 10)
# Poses par les boutons (sudo) : l'etat et les approbations ne s'ecrivent pas.
PLAN_WORKFLOW = {
    "state",
    "head_approved_by_id",
    "director_approved_by_id",
    "decision_due",
    "refusal_reason",
    "reminded",
    "escalated",
    "last_review_on",
}
COMMITTED_STATES = ("purchase", "done")


class HisHrTrainingPlan(models.Model):
    """Plan annuel de formation (W2-07 Δ1-2) : approuve une fois par la
    Responsable RH et le Directeur ; les sessions du plan sont alors
    pre-autorisees. Revu chaque trimestre."""

    _name = "his.hr.training.plan"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Training Plan"
    _order = "year desc, company_id"
    _rec_name = "year"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    year = fields.Integer(required=True, default=lambda self: fields.Date.today().year)
    currency_id = fields.Many2one(related="company_id.currency_id")
    budget = fields.Monetary(tracking=True)
    line_ids = fields.One2many("his.hr.training.plan.line", "plan_id", string="Lines")
    state = fields.Selection(
        [("draft", "Draft"), ("submitted", "Submitted"), ("approved", "Approved"), ("refused", "Refused")],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
        copy=False,
    )
    estimated_total = fields.Monetary(compute="_compute_amounts")
    committed_amount = fields.Monetary(compute="_compute_amounts", help="Confirmed training orders of the year.")
    remaining = fields.Monetary(compute="_compute_amounts")
    head_approved_by_id = fields.Many2one("res.users", string="Approved by HR Manager", readonly=True, copy=False)
    director_approved_by_id = fields.Many2one("res.users", string="Approved by Director", readonly=True, copy=False)
    decision_due = fields.Date(readonly=True, copy=False)
    reminded = fields.Boolean(readonly=True, copy=False)
    escalated = fields.Boolean(readonly=True, copy=False)
    refusal_reason = fields.Text(readonly=True, copy=False)
    last_review_on = fields.Date(readonly=True, copy=False)

    _plan_uniq = models.Constraint("unique(company_id, year)", "There is already a training plan for this year.")

    @api.model_create_multi
    def create(self, vals_list):
        plans = super().create(vals_list)
        # Sur le resultat : un defaut du contexte ne passe pas par les valeurs.
        if not self.env.su and any(
            plan.state != "draft" or any(plan[f] for f in PLAN_WORKFLOW - {"state"}) for plan in plans
        ):
            raise AccessError(_("A training plan moves through its buttons only."))
        return plans

    def write(self, vals):
        if not self.env.su and PLAN_WORKFLOW & set(vals):
            raise AccessError(_("A training plan moves through its buttons only."))
        if (
            not self.env.su
            and {"budget", "year", "company_id"} & set(vals)
            and self.filtered(lambda p: p.state not in ("draft", "refused"))
        ):
            raise UserError(_("The budget of a submitted or approved plan cannot change."))
        return super().write(vals)

    def _compute_display_name(self):
        for plan in self:
            plan.display_name = _("Training Plan %s", plan.year)

    @api.depends("budget", "line_ids.estimated_cost")
    def _compute_amounts(self):
        for plan in self:
            plan.estimated_total = sum(plan.line_ids.mapped("estimated_cost"))
            plan.committed_amount = plan._his_committed()
            plan.remaining = plan.budget - plan.committed_amount

    def _his_committed(self, exclude_event=None):
        """Commandes de formation confirmees des sessions de l'annee (dans le
        plan ou non : le budget est annuel), HT en monnaie de la societe."""
        self.ensure_one()
        start = datetime(self.year, 1, 1)
        orders = (
            self.env["purchase.order"]
            .sudo()
            .search(
                [
                    ("his_training_event_id", "!=", False),
                    ("his_training_event_id.company_id", "in", [self.company_id.id, False]),
                    ("his_training_event_id.date_begin", ">=", start),
                    ("his_training_event_id.date_begin", "<", start.replace(year=self.year + 1)),
                    ("state", "in", COMMITTED_STATES),
                ]
            )
        )
        if exclude_event:
            orders = orders.filtered(lambda o: o.his_training_event_id != exclude_event)
        return sum(o._his_amount_company() for o in orders)

    # --- Roles -------------------------------------------------------------------

    def _his_task(self, user, summary, date=None):
        self.sudo().activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date
        )

    def _his_done_tasks(self, user):
        self.sudo().activity_ids.filtered(lambda a: a.user_id == user).action_feedback()

    @api.model
    def _his_param(self, key, default):
        return param(self.env, key, default)

    # --- Circuit -----------------------------------------------------------------

    def action_submit(self):
        for plan in self:
            if plan.state != "draft":
                continue
            currency = plan.currency_id
            if currency.compare_amounts(plan.budget, 0) <= 0:
                raise UserError(_("Set the yearly training budget before submitting the plan."))
            if currency.compare_amounts(plan.estimated_total, plan.budget) > 0:
                raise UserError(
                    _(
                        "The plan costs %(total)s, above the budget of %(budget)s.",
                        total=currency.format(plan.estimated_total),
                        budget=currency.format(plan.budget),
                    )
                )
            plan.sudo().write(
                {
                    "state": "submitted",
                    "decision_due": fields.Date.context_today(self) + timedelta(days=DECISION_DAYS),
                    "reminded": False,
                    "escalated": False,
                    "head_approved_by_id": False,
                    "director_approved_by_id": False,
                }
            )
            for role in ("head", "director"):
                user = plan.company_id._his_hr_user(role)
                plan._his_task(
                    user, user._his_lang_env()._("Approve the training plan %s", plan.year), plan.decision_due
                )

    def _his_approver_roles(self):
        user = self.env.user
        roles = []
        if user.has_group("his_hr_dossier.group_hr_head"):
            roles.append("head")
        if user.has_group("his_hr_dossier.group_hr_director"):
            roles.append("director")
        return roles

    def action_approve(self):
        roles = self._his_approver_roles()
        if not roles:
            raise AccessError(_("Only the HR Manager and the Executive Director approve the training plan."))
        for plan in self.filtered(lambda p: p.state == "submitted").sudo():
            vals = {"%s_approved_by_id" % role: self.env.uid for role in roles}
            plan.write(vals)
            plan._his_done_tasks(self.env.user)
            if plan.head_approved_by_id and plan.director_approved_by_id:
                plan.state = "approved"
                plan.activity_ids.unlink()
                plan.message_post(body=_("Training plan approved: its sessions are pre-authorised."))

    def action_refuse(self, reason):
        if not self._his_approver_roles():
            raise AccessError(_("Only the HR Manager and the Executive Director refuse the training plan."))
        if not (reason or "").strip():
            raise UserError(_("Explain why the plan is refused."))
        for plan in self.filtered(lambda p: p.state == "submitted").sudo():
            plan.write({"state": "refused", "refusal_reason": reason})
            plan.activity_ids.unlink()
            plan.message_post(body=_("Training plan refused: %s", reason))

    def action_open_refuse(self):
        return self.env["his.hr.training.reason"]._his_open(self, "action_refuse", _("Refuse the Plan"))

    def action_reset(self):
        self.filtered(lambda p: p.state == "refused").sudo().state = "draft"

    # --- Taches planifiees --------------------------------------------------------

    @api.model
    def _cron_his_training(self, now=None):
        """Toutes les echeances de la formation, une fois par jour, chacune
        idempotente (gardee par son drapeau)."""
        now = now or fields.Datetime.now()
        self._his_cron_plans(now.date())
        self._his_cron_review(now.date())
        self.env["his.hr.development.action"]._his_cron_due(now.date())
        self._his_cron_steps(now)

    @api.model
    def _his_cron_steps(self, now):
        self.env["event.event"]._his_cron_sessions(now)

    @api.model
    def _his_cron_plans(self, today):
        for plan in self.sudo().search([("state", "=", "submitted"), ("decision_due", "<=", today)]):
            missing = []
            if not plan.head_approved_by_id:
                missing.append(plan.company_id._his_hr_user("head"))
            if not plan.director_approved_by_id:
                missing.append(plan.company_id._his_hr_user("director"))
            if not plan.reminded:
                for user in missing:
                    plan._his_task(user, user._his_lang_env()._("Reminder: approve the training plan %s", plan.year))
                plan.reminded = True
            elif not plan.escalated and plan.decision_due + timedelta(days=1) <= today:
                director = plan.company_id._his_hr_user("director")
                plan._his_task(
                    director, director._his_lang_env()._("Overdue: the training plan %s awaits approval", plan.year)
                )
                plan.escalated = True

    @api.model
    def _his_cron_review(self, today):
        if today.day != 1 or today.month not in QUARTER_STARTS:
            return
        for plan in self.sudo().search(
            [("state", "=", "approved"), ("year", "=", today.year), ("last_review_on", "!=", today)]
        ):
            user = plan.company_id._his_hr_user("training")
            plan._his_task(user, user._his_lang_env()._("Review the training plan %s for the quarter", plan.year))
            plan.last_review_on = today


class HisHrTrainingPlanLine(models.Model):
    _name = "his.hr.training.plan.line"
    _description = "Training Plan Line"
    _order = "plan_id, quarter, id"

    plan_id = fields.Many2one("his.hr.training.plan", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="plan_id.currency_id")
    name = fields.Char(required=True)
    theme_id = fields.Many2one("his.hr.training.theme", string="Theme")
    need_ids = fields.One2many("his.hr.training.need", "plan_line_id", string="Needs")
    quarter = fields.Selection([("1", "Q1"), ("2", "Q2"), ("3", "Q3"), ("4", "Q4")])
    provider_kind = fields.Selection(
        [("school", "Approved School"), ("htc", "HTC (internal)"), ("inhouse", "In-house (no cost)")],
        default="school",
    )
    headcount = fields.Integer(default=1)
    estimated_cost = fields.Monetary()
    outside_plan = fields.Boolean(readonly=True, help="Added after the plan was approved: its sessions are exceptions.")
    session_ids = fields.One2many("event.event", "his_plan_line_id", string="Sessions")

    def _his_check_editable(self):
        if self.env.su:
            return
        frozen = self.filtered(lambda line: line.plan_id.state not in ("draft", "refused") and not line.outside_plan)
        if frozen:
            raise UserError(_("%s belongs to a submitted or approved plan: add a new line instead.", frozen[0].name))

    def write(self, vals):
        if "outside_plan" in vals and not self.env.su:
            raise AccessError(_("A line added after the approval is marked by Odoo."))
        if set(vals) - {"need_ids"}:
            self._his_check_editable()
        if vals.get("plan_id") and not self.env.su:
            target = self.env["his.hr.training.plan"].browse(vals["plan_id"])
            if target.state not in ("draft", "refused"):
                raise UserError(_("%s is submitted or approved: add a new line to it instead.", target.display_name))
        return super().write(vals)

    def unlink(self):
        self._his_check_editable()
        return super().unlink()

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(vals.get("outside_plan") for vals in vals_list):
            raise AccessError(_("A line added after the approval is marked by Odoo."))
        lines = super().create(vals_list)
        if not self.env.su and lines.filtered("outside_plan"):
            raise AccessError(_("A line added after the approval is marked by Odoo."))
        lines.filtered(lambda line: line.plan_id.state == "approved").sudo().write({"outside_plan": True})
        return lines

    def action_create_session(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": "event.event",
            "view_mode": "form",
            # La fiche de session HIS, comme depuis le menu des sessions.
            "views": [(self.env.ref("his_hr_training.event_event_view_form_his_training_session").id, "form")],
            "context": {
                "his_training_view_ref": True,
                "default_name": self.name,
                "default_event_type_id": self.env.ref("his_hr_training.event_type_training").id,
                "default_his_plan_line_id": self.id,
                "default_his_theme_id": self.theme_id.id,
                "default_his_provider_kind": self.provider_kind,
                "default_his_cost": self.estimated_cost if self.provider_kind != "inhouse" else 0,
            },
        }
