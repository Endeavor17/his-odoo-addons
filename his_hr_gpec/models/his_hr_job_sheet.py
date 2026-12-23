from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import TALENT

AUTONOMY = [
    ("supervised", "Executes under Supervision"),
    ("own_tasks", "Autonomous on Own Tasks"),
    ("coordinates", "Autonomous, Coordinates Others"),
    ("direction", "Sets Direction"),
]
CONTENT = {"missions", "kpis", "scope", "autonomy", "career_prospects", "development_path"}


class HisHrJobSheet(models.Model):
    """Fiche de poste versionnee (GPEC Δ1). Une version par enregistrement : la
    version validee n'est jamais reecrite, la suivante la remplace."""

    _name = "his.hr.job.sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Job Sheet"
    _order = "job_id, version desc"

    job_id = fields.Many2one("hr.job", string="Job Position", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="job_id.company_id", store=True)
    department_id = fields.Many2one(related="job_id.department_id", store=True, string="Department")
    version = fields.Integer(readonly=True, copy=False)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("proposed", "Proposed"),
            ("current", "Current"),
            ("superseded", "Superseded"),
            ("refused", "Refused"),
        ],
        default="current",
        required=True,
        readonly=True,
        tracking=True,
    )
    missions = fields.Html(required=True)
    kpis = fields.Html(string="KPIs")
    scope = fields.Text(string="Scope of Responsibilities")
    autonomy = fields.Selection(AUTONOMY, string="Autonomy Level")
    career_prospects = fields.Text()
    development_path = fields.Text(string="Development Path")
    reason = fields.Text(string="Reason for the Change")
    proposed_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    proposed_on = fields.Date(readonly=True, copy=False)
    decided_by_id = fields.Many2one("res.users", string="Decided By", readonly=True, copy=False)
    decided_on = fields.Date(readonly=True, copy=False)
    refusal_reason = fields.Text(readonly=True, copy=False)
    # Pose en sudo a la creation : les responsables qui lisent l'historique du poste.
    manager_user_ids = fields.Many2many("res.users", "his_job_sheet_manager_rel", readonly=True, copy=False)
    holder_count = fields.Integer(compute="_compute_holder_count", compute_sudo=True)
    his_can_edit = fields.Boolean(compute="_compute_his_can_edit")
    his_is_talent = fields.Boolean(compute="_compute_his_can_edit")

    def _compute_display_name(self):
        for rec in self:
            # Pas encore enregistree : le client affiche « Nouveau ».
            rec.display_name = (
                self.env._("%(job)s - version %(v)s", job=rec.job_id.name, v=rec.version) if rec._origin else False
            )

    def _compute_holder_count(self):
        Employee = self.env["hr.employee"]
        for rec in self:
            rec.holder_count = Employee.search_count([("job_id", "=", rec.job_id.id)])

    @api.depends_context("uid")
    def _compute_his_can_edit(self):
        talent = self.env.user.has_group(TALENT)
        for rec in self:
            rec.his_is_talent = talent
            # Une fiche pas encore enregistree s'ecrit ; son statut par defaut (en vigueur) la verrouillait.
            rec.his_can_edit = bool(rec._his_allowed()) or (talent and not rec._origin)

    # --- Qui fait quoi --------------------------------------------------------------

    @api.model
    def _his_manager_users(self, job):
        """Les responsables d'un poste : ceux des titulaires et des departements qui les accueillent."""
        holders = self.env["hr.employee"].sudo().search([("job_id", "=", job.id)])
        return (holders.parent_id.user_id | holders.department_id.manager_id.user_id).filtered("active")

    @api.model
    def _his_manager_job_ids(self, user):
        Employee = self.env["hr.employee"].sudo()
        team = Employee.search(
            ["|", ("parent_id.user_id", "=", user.id), ("department_id.manager_id.user_id", "=", user.id)]
        )
        return team.job_id

    def _his_allowed(self):
        if self.env.su:
            return CONTENT | {"reason"}
        if self.state in ("superseded", "refused"):
            return set()
        # La version en vigueur n'est jamais reecrite : on en propose une nouvelle.
        if self.state in ("draft", "proposed") and self.env.user.has_group(TALENT):
            return CONTENT | {"reason"}
        if self.state == "draft" and self.proposed_by_id == self.env.user:
            return CONTENT | {"reason"}
        return set()

    # --- CRUD -----------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.user.has_group(TALENT):
            raise AccessError(self.env._("A manager proposes a change from the current job sheet."))
        for vals in vals_list:
            job = self.env["hr.job"].browse(vals["job_id"])
            last = self.sudo().search([("job_id", "=", job.id)], order="version desc", limit=1).version
            vals["version"] = (last or 0) + 1
            vals["manager_user_ids"] = [(6, 0, self._his_manager_users(job).ids)]
        sheets = super().create(vals_list)
        sheets.filtered(lambda s: s.state == "current")._his_make_current()
        return sheets

    def write(self, vals):
        if not self.env.su:
            for rec in self:
                if set(vals) - rec._his_allowed():
                    raise AccessError(self.env._("This job sheet is not yours to change at this step."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_drafts_by_talent(self):
        if not self.env.su and (
            not self.env.user.has_group(TALENT)
            or self.filtered(lambda s: s.state in ("current", "superseded", "refused"))
        ):
            raise AccessError(self.env._("A validated job sheet is kept in the history."))

    # --- Parcours -------------------------------------------------------------------

    def _his_make_current(self):
        for rec in self:
            older = self.sudo().search(
                [("job_id", "=", rec.job_id.id), ("state", "=", "current"), ("id", "!=", rec.id)]
            )
            older.write({"state": "superseded"})
            rec.sudo().write({"state": "current", "decided_by_id": self.env.uid, "decided_on": fields.Date.today()})

    @api.model
    def his_propose(self, job):
        """Le responsable part de la version en vigueur et propose un changement."""
        job.ensure_one()
        talent = self.env.user.has_group(TALENT)
        if not talent and job not in self._his_manager_job_ids(self.env.user):
            raise AccessError(self.env._("You propose changes for your team's jobs only."))
        current = self.sudo().search([("job_id", "=", job.id), ("state", "=", "current")], limit=1)
        vals = {name: current[name] for name in CONTENT} if current else {"missions": "<p></p>"}
        vals.update({"job_id": job.id, "state": "draft", "proposed_by_id": self.env.uid})
        return self.sudo().create(vals).with_env(self.env)

    def action_his_propose_from_job(self):
        """Bouton du formulaire : proposer un changement a partir de cette version."""
        self.ensure_one()
        draft = self.his_propose(self.job_id)
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": draft.id, "view_mode": "form"}

    def action_submit(self):
        for rec in self:
            if rec.state != "draft" or rec.proposed_by_id != self.env.user:
                raise AccessError(self.env._("Only the author submits a draft job sheet."))
            if not (rec.reason or "").strip():
                raise UserError(self.env._("Write the reason for the change first."))
            rec.sudo().write({"state": "proposed", "proposed_on": fields.Date.today()})
            talent = (
                rec.job_id.company_id._his_hr_user("talent")
                if rec.job_id.company_id
                else self.env.company._his_hr_user("talent")
            )
            rec.sudo().activity_schedule(
                "mail.mail_activity_data_todo",
                summary=talent._his_lang_env()._("Job sheet change proposed: %s", rec.job_id.name),
                user_id=talent.id,
            )

    def _his_check_talent(self):
        if not (self.env.su or self.env.user.has_group(TALENT)):
            raise AccessError(self.env._("Only Talent Acquisition validates a job sheet."))

    def action_validate(self):
        self._his_check_talent()
        for rec in self.filtered(lambda s: s.state in ("draft", "proposed")):
            rec._his_make_current()
            rec.sudo().activity_ids.unlink()
            rec._his_tell_proposer(self.env._("Your job sheet change was validated."))

    def action_refuse(self, reason):
        self._his_check_talent()
        for rec in self.filtered(lambda s: s.state == "proposed"):
            rec.sudo().write(
                {
                    "state": "refused",
                    "refusal_reason": reason,
                    "decided_by_id": self.env.uid,
                    "decided_on": fields.Date.today(),
                }
            )
            rec.sudo().activity_ids.unlink()
            rec._his_tell_proposer(self.env._("Your job sheet change was not kept."))

    def _his_tell_proposer(self, body):
        if self.proposed_by_id and self.proposed_by_id != self.env.user:
            self.sudo().message_post(body=body, partner_ids=self.proposed_by_id.partner_id.ids)


class HisHrJobSheetRefuse(models.TransientModel):
    _name = "his.hr.job.sheet.refuse"
    _description = "Refuse a Job Sheet Change"

    sheet_id = fields.Many2one("his.hr.job.sheet", required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.sheet_id.action_refuse(self.reason)
        return {"type": "ir.actions.act_window_close"}


class HrJob(models.Model):
    _inherit = "hr.job"

    his_sheet_id = fields.Many2one(
        "his.hr.job.sheet", string="Job Sheet", compute="_compute_his_sheet", compute_sudo=True
    )
    his_sheet_count = fields.Integer(compute="_compute_his_sheet", compute_sudo=True)

    def _compute_his_sheet(self):
        Sheet = self.env["his.hr.job.sheet"]
        for job in self:
            sheets = Sheet.search([("job_id", "=", job.id)])
            job.his_sheet_id = sheets.filtered(lambda s: s.state == "current")[:1]
            job.his_sheet_count = len(sheets)

    def action_his_job_sheets(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_gpec.action_his_job_sheet")
        action["domain"] = [("job_id", "=", self.id)]
        action["context"] = {"default_job_id": self.id}
        return action
