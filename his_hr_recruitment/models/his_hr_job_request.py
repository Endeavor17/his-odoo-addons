import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

REASONS = [
    ("plan", "Planned position"),
    ("outside", "Outside the plan"),
    ("replacement", "Replacement"),
    ("urgent", "Urgent"),
]
DECISIONS = [
    ("recruit", "Recruit"),
    ("training", "Training"),
    ("mobility", "Internal mobility"),
    ("reorganisation", "Reorganisation"),
    ("refuse", "Refuse"),
]
STATES = [
    ("draft", "Draft"),
    ("submitted", "Submitted"),
    ("director", "Awaiting Director"),
    ("approved", "Approved"),
    ("refused", "Refused"),
    ("other", "Other Solution"),
    ("cancelled", "Cancelled"),
]
# Ce que le directeur ecrit sur une demande : sa decision, la fourchette et le budget.
# Poses par les boutons et la reponse a l'offre (sudo), jamais ecrits, RH compris.
BUTTON_FIELDS = {
    "state",
    "decided_by_id",
    "decided_on",
    "director_due",
    "director_reminded",
    "director_escalated",
    "hired_count",
}
DIRECTOR_FIELDS = {"decision", "decision_note", "salary_min", "salary_max", "budget"}
# Ce que la demandeuse n'ecrit jamais, meme sur son brouillon (relecture I7).
DECIDED_FIELDS = {
    "state",
    "decision",
    "decision_note",
    "decided_by_id",
    "decided_on",
    "director_due",
    "director_reminded",
    "director_escalated",
    "hired_count",
    "requester_id",
    "year",
    "salary_min",
    "salary_max",
    "budget",
}


class HisHrJobRequest(models.Model):
    """La demande de poste du responsable (W2-06, p.1 Δ1-2) : la Responsable
    RH la confronte au plan d'effectifs ; hors plan, le directeur decide par
    ecrit, dans un delai, parmi toutes les solutions."""

    _name = "his.hr.job.request"
    _description = "Job Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"
    _rec_name = "job_title"

    job_title = fields.Char(required=True, tracking=True)
    job_id = fields.Many2one("hr.job", string="Existing Job Position", tracking=True)
    department_id = fields.Many2one("hr.department")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    requester_id = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, readonly=True)
    year = fields.Integer(default=lambda self: fields.Date.today().year, readonly=True)
    headcount = fields.Integer(default=1, required=True)
    hired_count = fields.Integer(readonly=True, copy=False, help="Offers accepted on this request.")
    reason = fields.Selection(REASONS, required=True, default="plan")
    description = fields.Html(string="Job Description", default=lambda self: self._his_default_description())
    description_version_id = fields.Many2one(
        "his.hr.job.description",
        string="Template Version",
        readonly=True,
        default=lambda self: self.env["his.hr.job.description"]._his_current(),
    )
    logistics = fields.Text(help="Office, computer, phone, access: what the new person needs on day one.")
    interview_notes = fields.Html(string="Interview with the Requester")
    opinion_ids = fields.One2many("his.hr.job.request.opinion", "request_id", string="Opinions")
    in_plan = fields.Boolean(compute="_compute_in_plan")
    salary_min = fields.Monetary(groups="his_hr_dossier.group_hr_head,his_hr_dossier.group_hr_director")
    salary_max = fields.Monetary(groups="his_hr_dossier.group_hr_head,his_hr_dossier.group_hr_director")
    budget = fields.Monetary(groups="his_hr_dossier.group_hr_head,his_hr_dossier.group_hr_director")
    decision = fields.Selection(DECISIONS, tracking=True)
    decision_note = fields.Html(string="Written Decision")
    decided_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    decided_on = fields.Date(readonly=True, copy=False)
    director_due = fields.Date(string="Decision Due", readonly=True, copy=False)
    director_reminded = fields.Boolean(readonly=True, copy=False)
    director_escalated = fields.Boolean(readonly=True, copy=False)
    state = fields.Selection(STATES, default="draft", required=True, tracking=True, copy=False, readonly=True)

    @api.model
    def _his_default_description(self):
        return self.env["his.hr.job.description"]._his_current().body

    # --- Plan (regle 5 du plan) -------------------------------------------------

    @api.depends("job_id", "headcount", "year")
    def _compute_in_plan(self):
        Plan = self.env["his.hr.headcount.plan"].sudo()
        for req in self:
            line = req.job_id and Plan.search([("year", "=", req.year), ("job_id", "=", req.job_id.id)], limit=1)
            if not line:
                req.in_plan = False
                continue
            employees = self.env["hr.employee"].sudo().search_count([("job_id", "=", req.job_id.id)])
            others = self.sudo().search(
                [
                    ("id", "!=", req._origin.id or 0),
                    ("job_id", "=", req.job_id.id),
                    ("year", "=", req.year),
                    ("state", "=", "approved"),
                ]
            )
            still_open = sum(max(0, r.headcount - r.hired_count) for r in others)
            req.in_plan = line.planned >= employees + still_open + req.headcount

    # --- Outils -------------------------------------------------------------------

    def _his_param(self, key, default):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default) or default)

    def _his_task(self, user, summary, date_deadline=None):
        self.sudo().activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date_deadline
        )

    def _his_is(self, xmlid):
        return self.env.su or self.env.user.has_group(xmlid)

    @api.model_create_multi
    def create(self, vals_list):
        hr = self.env.su or self.env.user.has_group("hr.group_hr_user")
        if not hr and any(set(vals) & DECIDED_FIELDS for vals in vals_list):
            raise AccessError(_("A request starts as a draft: the decision belongs to HR and the director."))
        requests = super().create(vals_list)
        # Sur le resultat : un default_* du contexte ne passe pas par les valeurs.
        if not self.env.su and any(
            req.state != "draft" or any(req[f] for f in BUTTON_FIELDS - {"state"}) for req in requests
        ):
            raise AccessError(_("A job request moves through its buttons only."))
        return requests

    def write(self, vals):
        if not self.env.su and BUTTON_FIELDS & vals.keys():
            raise AccessError(_("A job request moves through its buttons only."))
        if not self.env.su and not self.env.user.has_group("hr.group_hr_user"):
            if self.env.user.has_group("his_hr_dossier.group_hr_director") and set(vals) <= DIRECTOR_FIELDS:
                pass
            elif set(vals) & DECIDED_FIELDS or self.filtered(lambda r: r.state != "draft"):
                raise AccessError(_("A submitted request is changed by HR only."))
        res = super().write(vals)
        if {"salary_min", "salary_max"} & set(vals):
            # Fourchette revue apres approbation : le poste suit.
            for req in self.sudo().filtered(lambda r: r.state == "approved" and r.job_id):
                req.job_id.write({"his_salary_min": req.salary_min, "his_salary_max": req.salary_max})
        return res

    # --- Deroule --------------------------------------------------------------------

    def action_submit(self):
        today = fields.Date.today()
        for req in self:
            if not (self._his_is("hr.group_hr_user") or req.requester_id == self.env.user):
                raise AccessError(_("Only the requester or HR submits a request."))
            if req.state != "draft":
                continue
            if req.reason in ("plan", "outside") and not req.company_id._his_request_window_open(today):
                raise UserError(
                    _("The yearly request window is closed: only replacement or urgent requests are accepted.")
                )
            req.sudo().state = "submitted"
            talent = req.company_id._his_hr_user("talent")
            req._his_task(
                talent,
                talent._his_lang_env()._(
                    "Interview %(requester)s about the request %(job)s",
                    requester=req.requester_id.name,
                    job=req.job_title,
                ),
            )

    def action_check_plan(self):
        if not self._his_is("his_hr_dossier.group_hr_head"):
            raise AccessError(_("Only the HR Manager checks a request against the plan."))
        days = self._his_param("director_decision_days", 30)
        for req in self.filtered(lambda r: r.state == "submitted").sudo():
            if req.in_plan:
                req._his_approve()
                continue
            req.write({"state": "director", "director_due": fields.Date.today() + timedelta(days=days)})
            director = req.company_id._his_hr_user("director")
            req._his_task(
                director,
                director._his_lang_env()._("Decide on the job request %s (outside the plan)", req.job_title),
                req.director_due,
            )

    def action_decide(self):
        if not self._his_is("his_hr_dossier.group_hr_director"):
            raise AccessError(_("Only the Executive Director decides a request outside the plan."))
        for req in self.filtered(lambda r: r.state == "director").sudo():
            if not req.decision or not (req.decision_note or "").strip() or req.decision_note == "<p><br></p>":
                raise UserError(_("Choose a decision and write it down: the requester receives it."))
            req.write({"decided_by_id": self.env.uid, "decided_on": fields.Date.today()})
            req.activity_ids.action_feedback()
            if req.decision == "recruit":
                req._his_approve()
            else:
                req.state = "refused" if req.decision == "refuse" else "other"
                req._his_notify_requester()

    def _his_approve(self):
        """Le poste est cree ou mis a jour et marque « recrutement du
        personnel » ; la demandeuse devient interviewer du poste, ce qui lui
        ouvre les candidatures (regle d'interviewer du coeur)."""
        for req in self.sudo():
            job = req.job_id
            if job:
                job.write({"no_of_recruitment": job.no_of_recruitment + req.headcount})
                if req.description:
                    job.description = req.description
            else:
                job = self.env["hr.job"].create(
                    {
                        "name": req.job_title,
                        "department_id": req.department_id.id,
                        "description": req.description,
                        "no_of_recruitment": req.headcount,
                        "company_id": req.company_id.id,
                        # Sinon le recruteur serait qui approuve (directeur, OdooBot) : recette 2026-11-30.
                        "user_id": req.company_id._his_hr_user("talent").id,
                    }
                )
            if not job.user_id.active:
                job.user_id = req.company_id._his_hr_user("talent")
            job.write(
                {
                    "his_staff": True,
                    "his_request_id": req.id,
                    "his_requester_id": req.requester_id.id,
                    "his_salary_min": req.salary_min,
                    "his_salary_max": req.salary_max,
                    "interviewer_ids": [(4, req.requester_id.id)],
                }
            )
            req.write({"job_id": job.id, "state": "approved"})
            req._his_notify_requester()

    def _his_notify_requester(self):
        template = self.env.ref("his_hr_recruitment.mail_template_request_decision").sudo()
        for req in self:
            template.with_context(lang=his_lang(self.env, req.requester_id.lang)).send_mail(req.id)

    def action_cancel(self):
        for req in self:
            if not (self._his_is("hr.group_hr_user") or req.requester_id == self.env.user):
                raise AccessError(_("Only the requester or HR cancels a request."))
        self.filtered(lambda r: r.state in ("draft", "submitted", "director")).sudo().write({"state": "cancelled"})

    @api.model
    def _cron_director_deadlines(self, today=None):
        """Relance le directeur avant l'echeance, puis previent la Responsable
        RH a l'echeance : aucune attente sans escalade."""
        today = today or fields.Date.today()
        before = self._his_param("director_reminder_days", 7)
        for req in self.sudo().search([("state", "=", "director"), ("director_due", "!=", False)]):
            try:
                with self.env.cr.savepoint():
                    if not req.director_reminded and req.director_due - timedelta(days=before) <= today:
                        director = req.company_id._his_hr_user("director")
                        req._his_task(
                            director,
                            director._his_lang_env()._(
                                "Reminder: decide on the job request %(job)s before %(date)s",
                                job=req.job_title,
                                date=fields.Date.to_string(req.director_due),
                            ),
                            req.director_due,
                        )
                        req.director_reminded = True
                    if not req.director_escalated and req.director_due <= today:
                        head = req.company_id._his_hr_user("head")
                        req._his_task(
                            head,
                            head._his_lang_env()._("No director decision yet on the job request %s", req.job_title),
                        )
                        req.director_escalated = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Job request %s: deadline step failed", req.id)
