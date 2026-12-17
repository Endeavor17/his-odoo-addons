from datetime import timedelta

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang_id
from odoo.exceptions import AccessError, UserError

DECISIONS = [("confirm", "Confirm"), ("renew", "Renew"), ("end", "Do Not Renew")]
REPORTS = {
    "confirm": "his_hr_lifecycle.report_contract_confirmation",
    "renew": "his_hr_lifecycle.report_contract_amendment",
    "end": "his_hr_lifecycle.report_contract_end_notice",
}
# Ce que la responsable d'equipe peut ecrire sur une revue de son equipe.
MANAGER_FIELDS = {"recommendation", "manager_comment"}
# Poses par les boutons (sudo).
REVIEW_WORKFLOW = {
    "state",
    "decided_by_id",
    "decided_on",
    "ack_id",
    "departure_id",
    "deadline_id",
    "manager_user_id",
    "survey_input_id",
}
# Saisis par la RH avant la decision ; figes ensuite.
HEAD_FIELDS = {"decision", "new_end_date"}


class HisHrContractReview(models.Model):
    """W2-05 : evaluation a J-30 avant la fin d'essai ou de CDD, decision de la
    Responsable RH, lettre generee, decharge, trace au CV interne."""

    _name = "his.hr.contract.review"
    _description = "Contract Review"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "due_date desc, id desc"

    name = fields.Char(compute="_compute_name")
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="restrict")
    kind = fields.Selection(
        [("trial_end", "End of Probation"), ("contract_end", "End of Fixed-Term Contract")], required=True
    )
    due_date = fields.Date(required=True)
    deadline_id = fields.Many2one("his.hr.deadline", readonly=True, index=True)
    manager_user_id = fields.Many2one("res.users", string="Evaluating Manager", readonly=True)
    survey_input_id = fields.Many2one("survey.user_input", string="Manager Evaluation", readonly=True)
    recommendation = fields.Selection(DECISIONS, tracking=True)
    manager_comment = fields.Text()
    hr_evaluation = fields.Html(string="HR Evaluation", groups="hr.group_hr_user")
    decision = fields.Selection(DECISIONS, tracking=True)
    new_end_date = fields.Date(string="New End Date")
    decided_by_id = fields.Many2one("res.users", readonly=True)
    decided_on = fields.Date(readonly=True)
    ack_id = fields.Many2one("his.hr.acknowledgement", string="Acknowledgement", readonly=True)
    departure_id = fields.Many2one("his.hr.departure", readonly=True)
    state = fields.Selection(
        [
            ("sent", "Sent to Manager"),
            ("evaluated", "Evaluated"),
            ("decided", "Decided"),
            ("notified", "Notified"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
        ],
        default="sent",
        required=True,
        tracking=True,
    )

    @api.depends("kind", "employee_id")
    def _compute_name(self):
        labels = dict(self._fields["kind"]._description_selection(self.env))
        for review in self:
            review.name = "%s - %s" % (labels.get(review.kind, ""), review.employee_id.name or "")

    @api.model_create_multi
    def create(self, vals_list):
        reviews = super().create(vals_list)
        if not self.env.su and any(
            review.state != "sent"
            or any(review[f] for f in REVIEW_WORKFLOW - {"state", "deadline_id", "manager_user_id"})
            for review in reviews
        ):
            raise AccessError(_("A contract review moves through its buttons only."))
        return reviews

    def write(self, vals):
        if not self.env.su and REVIEW_WORKFLOW & vals.keys():
            raise AccessError(_("A contract review moves through its buttons only."))
        if (
            not self.env.su
            and HEAD_FIELDS & vals.keys()
            and self.filtered(lambda r: r.state not in ("sent", "evaluated"))
        ):
            raise AccessError(_("A contract review moves through its buttons only."))
        if not self.env.su and not self.env.user.has_group("hr.group_hr_user"):
            if set(vals) - MANAGER_FIELDS:
                raise AccessError(_("A team manager only gives the recommendation and a comment."))
            if self.filtered(lambda r: r.manager_user_id != self.env.user or r.state != "sent"):
                raise AccessError(_("Only the evaluating manager gives the recommendation, before it is sent."))
        return super().write(vals)

    # --- Ouverture, depuis l'echeancier ------------------------------------

    @api.model
    def _his_open_for_deadline(self, deadline):
        existing = self.sudo().search([("deadline_id", "=", deadline.id)], limit=1)
        if existing:
            return existing
        emp = deadline.employee_id.sudo()
        manager = emp.parent_id.user_id.filtered("active") or (emp.company_id or self.env.company)._his_hr_user("head")
        review = self.sudo().create(
            {
                "employee_id": emp.id,
                "kind": deadline.kind,
                "due_date": deadline.date,
                "deadline_id": deadline.id,
                "manager_user_id": manager.id,
            }
        )
        review._his_send_evaluation()
        return review

    def _his_send_evaluation(self):
        survey = self.env.ref("his_hr_lifecycle.survey_contract_evaluation").sudo()
        for review in self.sudo():
            answer = survey._create_answer(
                user=review.manager_user_id,
                check_attempts=False,
                lang_id=his_lang_id(self.env, review.manager_user_id.lang),
            )
            review.survey_input_id = answer
            link = answer.get_base_url() + answer.get_start_url()
            review.activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=review.due_date - timedelta(days=review.deadline_id.escalation_days or 0),
                summary=review.manager_user_id._his_lang_env()._(
                    "Evaluate %s before the end of the contract", review.employee_id.name
                ),
                note=Markup('<p><a href="%s">%s</a></p>') % (link, _("Open the evaluation form")),
                user_id=review.manager_user_id.id,
            )

    def action_submit_recommendation(self):
        for review in self.filtered(lambda r: r.state == "sent"):
            if not review.recommendation:
                raise UserError(_("Choose a recommendation first."))
            if not (
                self.env.su or self.env.user.has_group("hr.group_hr_user") or review.manager_user_id == self.env.user
            ):
                raise AccessError(_("Only the evaluating manager submits the recommendation."))
            review.sudo().write({"state": "evaluated"})
            review.sudo().activity_ids.action_feedback()
            review.sudo().deadline_id.action_done()
            # L'echeance close, la decision a desormais une proprietaire.
            company = review.employee_id.company_id or self.env.company
            head = company._his_hr_user("head")
            review.sudo().activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=review.due_date,
                summary=head._his_lang_env()._("Decide on the contract of %s", review.employee_id.name),
                user_id=head.id,
            )

    # --- Decision -----------------------------------------------------------

    def action_decide(self):
        if not self.env.user.has_group("his_hr_dossier.group_hr_head"):
            raise AccessError(_("Only the HR Manager decides on a contract."))
        for review in self.filtered(lambda r: r.state in ("sent", "evaluated")):
            if not review.decision:
                raise UserError(_("Choose the decision first."))
            version = review.employee_id.sudo().current_version_id
            # Renouveler une periode d'essai deplace sa fin, pas celle du contrat.
            end_field = "trial_date_end" if review.kind == "trial_end" else "contract_date_end"
            if review.decision == "renew" and (
                not review.new_end_date or (version[end_field] and review.new_end_date <= version[end_field])
            ):
                raise UserError(_("The new end date must be later than the current one."))
            review.sudo().write({"state": "decided", "decided_by_id": self.env.uid, "decided_on": fields.Date.today()})
            # Decidee sans recommandation : l'evaluation demandee n'a plus d'objet.
            review.sudo().activity_ids.action_feedback()
            # Clore l'echeance AVANT de deplacer la date : la nouvelle date doit
            # ouvrir une nouvelle echeance, pas rouvrir l'ancienne.
            review.sudo().deadline_id.action_done()
            if review.decision == "renew":
                version[end_field] = review.new_end_date
            review._his_after_decision()
            report = REPORTS[review.decision]
            ack = self.env["his.hr.acknowledgement"]._his_request(
                review, self.env.ref(report).name, report, review.employee_id
            )
            review.sudo().write({"ack_id": ack.id, "state": "notified"})

    def _his_after_decision(self):
        """Une fin de contrat ouvre le depart, en brouillon : la RH
        administrative l'enregistre (la lettre de fin est deja partie)."""
        for review in self.filtered(lambda r: r.decision == "end" and not r.departure_id):
            departure = (
                self.env["his.hr.departure"]
                .sudo()
                .create(
                    {
                        "employee_id": review.employee_id.id,
                        "reason": "trial_failed" if review.kind == "trial_end" else "contract_end",
                        "effective_date": review.due_date,
                        "review_id": review.id,
                    }
                )
            )
            review.sudo().departure_id = departure

    def _his_on_acknowledged(self, ack):
        for review in self.filtered(lambda r: r.ack_id == ack and r.state == "notified"):
            # Le CV est lu par tout le personnel : seule une suite positive y
            # figure, sans l'evaluation RH, qui reste sur la revue.
            if review.decision != "end":
                labels = dict(self._fields["decision"]._description_selection(self.env))
                title = _("Probation evaluation") if review.kind == "trial_end" else _("Contract review")
                self.env["hr.resume.line"].sudo().create(
                    {
                        "employee_id": review.employee_id.id,
                        "name": "%s: %s" % (title, labels[review.decision]),
                        "date_start": review.decided_on,
                    }
                )
            review.sudo().state = "done"
