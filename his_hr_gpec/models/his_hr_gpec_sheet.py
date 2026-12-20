from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import DECISION_KINDS, DIRECTOR, HEAD, HR_READ, SHEET_KINDS, SHEET_STATES, TALENT


class HisHrGpecSheet(models.Model):
    """Fiche d'un departement dans la campagne GPEC : preparation, calibrage,
    validation en lot, decisions du Directeur (spec 6.4)."""

    _name = "his.hr.gpec.sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "GPEC Department Sheet"
    _order = "campaign_id desc, kind, name"

    name = fields.Char(compute="_compute_name", store=True)
    campaign_id = fields.Many2one("his.hr.gpec.campaign", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="campaign_id.company_id", store=True)
    year = fields.Integer(related="campaign_id.year", store=True)
    kind = fields.Selection(SHEET_KINDS, required=True, default="department", readonly=True)
    department_id = fields.Many2one("hr.department", readonly=True, index=True)
    director_run = fields.Boolean(compute="_compute_director_run", store=True, string="Run by the Director")
    manager_user_id = fields.Many2one("res.users", string="Department Manager", readonly=True, index=True)
    state = fields.Selection(SHEET_STATES, default="prepare", required=True, readonly=True, tracking=True)
    calibration_date = fields.Date(string="Calibration Meeting")
    calibration_notes = fields.Text(string="Calibration Minutes")
    return_reasons = fields.Text(string="Returns to Calibration", readonly=True, groups=HR_READ)
    review_ids = fields.One2many("his.hr.gpec.review", "sheet_id", string="Reviews")
    decision_ids = fields.One2many("his.hr.gpec.decision", "sheet_id", string="Department Decisions")
    table_line_ids = fields.One2many("his.hr.gpec.table.line", "sheet_id", string="GPEC Table")
    review_count = fields.Integer(compute="_compute_review_count", compute_sudo=True)
    decided_by_id = fields.Many2one("res.users", string="Decided By", readonly=True)
    decided_on = fields.Date(readonly=True)
    his_can_prepare = fields.Boolean(compute="_compute_his_can")
    his_can_validate = fields.Boolean(compute="_compute_his_can")
    his_can_decide = fields.Boolean(compute="_compute_his_can")

    _campaign_sheet_uniq = models.Constraint(
        "unique(campaign_id, kind, department_id)", "One sheet per department and campaign."
    )

    @api.depends("kind", "department_id")
    def _compute_name(self):
        labels = {
            "management": _("Management"),
            "hr": _("HR Team"),
            "none": _("No Department"),
        }
        for sheet in self:
            sheet.name = sheet.department_id.name if sheet.kind == "department" else labels[sheet.kind]

    @api.depends("kind")
    def _compute_director_run(self):
        for sheet in self:
            sheet.director_run = sheet.kind in ("management", "hr")

    def _compute_review_count(self):
        counts = dict(
            self.env["his.hr.gpec.review"]._read_group([("sheet_id", "in", self.ids)], ["sheet_id"], ["__count"])
        )
        for sheet in self:
            sheet.review_count = counts.get(sheet, 0)

    # --- Qui agit ------------------------------------------------------------------

    def _his_can(self, step):
        """step : 'prepare' (remplir, calibrer, soumettre), 'validate', 'decide'."""
        self.ensure_one()
        # Pas de raccourci sudo : les gardes lisent la fiche en sudo, l'utilisateur reste le vrai.
        user = self.env.user
        if self.director_run:
            return user.has_group(DIRECTOR)
        if step == "prepare":
            return user.has_group(TALENT)
        if step == "validate":
            return user.has_group(HEAD)
        return user.has_group(DIRECTOR)

    @api.depends_context("uid")
    @api.depends("state", "director_run")
    def _compute_his_can(self):
        for sheet in self:
            sheet.his_can_prepare = sheet.state in ("prepare", "calibration") and sheet._his_can("prepare")
            sheet.his_can_validate = sheet.state == "validation" and sheet._his_can("validate")
            sheet.his_can_decide = sheet.state == "decision" and sheet._his_can("decide")

    def _his_actor(self, step):
        """Le titulaire qui recoit la tache de l'etape."""
        self.ensure_one()
        company = self.company_id
        if self.director_run or step == "decide":
            return company._his_hr_user("director")
        return company._his_hr_user({"prepare": "talent", "validate": "head"}[step])

    def _his_task(self, user, summary, deadline):
        self.ensure_one()
        self.sudo().activity_schedule(
            "mail.mail_activity_data_todo",
            summary=summary,
            user_id=user.id,
            date_deadline=deadline or fields.Date.context_today(self),
        )

    def _his_close_tasks(self):
        self.sudo().activity_ids.unlink()

    def _his_task_prepare(self):
        for sheet in self:
            user = sheet._his_actor("prepare")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC: prepare the reviews of %s", sheet.name),
                sheet.campaign_id.calibration_deadline,
            )

    def _his_check(self, step, states, message):
        self.check_access("read")
        for sheet in self:
            if sheet.state not in states:
                raise UserError(_("%(sheet)s is not at this step.", sheet=sheet.name))
            if not sheet._his_can(step):
                raise AccessError(message)

    # --- Parcours (spec 6.4) ---------------------------------------------------------

    def action_ready(self):
        self._his_check("prepare", ("prepare",), _("Only the person preparing the sheet sends it to calibration."))
        for sheet in self:
            todo = sheet.sudo().review_ids.filtered(lambda r: not (r.potential and r.category_id))
            if todo:
                raise UserError(
                    _("Set the potential and the category of: %s", ", ".join(todo.employee_id.mapped("name")))
                )
        for sheet in self.sudo():
            sheet._his_close_tasks()
            sheet.state = "calibration"
            user = sheet.manager_user_id or sheet._his_actor("prepare")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC calibration meeting for %s", sheet.name),
                sheet.campaign_id.calibration_deadline,
            )
        return True

    def action_submit(self):
        self._his_check("prepare", ("calibration",), _("Only the person preparing the sheet submits it."))
        for sheet in self:
            if not sheet.calibration_date:
                raise UserError(_("Enter the date of the calibration meeting of %s first.", sheet.name))
        for sheet in self.sudo():
            sheet._his_close_tasks()
            sheet.state = "validation"
            user = sheet._his_actor("validate")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC: validate %s", sheet.name),
                sheet.campaign_id.validation_deadline,
            )
        return True

    def action_validate(self):
        # Tout verifier avant d'ecrire : un lot refuse ne laisse rien a moitie fait.
        self._his_check("validate", ("validation",), _("Only the HR Manager validates a GPEC sheet."))
        for sheet in self.sudo():
            sheet._his_close_tasks()
            sheet.state = "decision"
            user = sheet._his_actor("decide")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC: decide for %s", sheet.name),
                sheet.campaign_id.decision_deadline,
            )
        self.env["his.hr.gpec.table.line"].sudo()._his_build(self.sudo())
        return True

    def action_return(self, reason):
        self._his_check("validate", ("validation",), _("Only the HR Manager returns a GPEC sheet."))
        for sheet in self.sudo():
            sheet._his_close_tasks()
            stamp = "%s: %s" % (fields.Date.today(), reason)
            sheet.write(
                {
                    "state": "calibration",
                    "return_reasons": "\n".join(filter(None, [sheet.return_reasons, stamp])),
                }
            )
            sheet.message_post(body=_("Returned to calibration."))
            user = sheet._his_actor("prepare")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC: %s returned to calibration", sheet.name),
                sheet.campaign_id.validation_deadline,
            )
        return True

    # --- Decisions du Directeur et routage (spec 6.7) -------------------------------

    def action_approve_all(self):
        self._his_check("decide", ("decision",), _("Only the Director decides."))
        self.sudo().review_ids.action_ids.filtered(lambda a: not a.decision).write({"decision": "approved"})
        return True

    def action_decide(self):
        self._his_check("decide", ("decision",), _("Only the Director decides."))
        for sheet in self.sudo():
            undecided = sheet.review_ids.action_ids.filtered(lambda a: not a.decision)
            if undecided:
                raise UserError(_("Decide every proposed action first (%s left).", len(undecided)))
        for sheet in self.sudo():
            sheet._his_close_tasks()
            sheet._his_route()
            sheet.write({"state": "done", "decided_by_id": self.env.uid, "decided_on": fields.Date.today()})
            self.env["his.hr.gpec.table.line"]._his_build(sheet)
            if sheet.manager_user_id:
                lang = sheet.manager_user_id._his_lang_env()
                sheet.message_post(
                    body=lang._(
                        "The GPEC decisions for %s are final; the actions you own are in your team's development plans.",
                        sheet.name,
                    ),
                    partner_ids=sheet.manager_user_id.partner_id.ids,
                )
        return True

    def _his_holder_not(self, roles, employee):
        """Le premier titulaire des roles qui n'est pas la personne concernee, sinon le Directeur."""
        own = employee.sudo().user_id
        for role in roles:
            user = self.company_id._his_hr_user(role)
            if user and user != own:
                return user
        return self.company_id._his_hr_user("director")

    def _his_route(self):
        """Idempotent : chaque ligne garde ce qu'elle a cree (action, tache, routage)."""
        self.ensure_one()
        Action = self.env["his.hr.development.action"].sudo()
        today = fields.Date.context_today(self)
        due = today + relativedelta(months=3)
        for line in self.review_ids.action_ids.filtered(lambda a: a.decision == "approved"):
            emp = line.employee_id
            if line.kind in ("training", "coaching", "mentoring", "mobility", "other"):
                if line.development_action_id:
                    continue
                if line.kind == "training":
                    owner = self._his_holder_not(("training", "talent", "head"), emp)
                elif line.kind == "mobility":
                    owner = self._his_holder_not(("talent", "head"), emp)
                else:
                    manager = emp.sudo().parent_id.user_id
                    owner = (
                        manager if manager and manager != emp.user_id else self._his_holder_not(("talent", "head"), emp)
                    )
                line.development_action_id = Action.create(
                    {
                        "employee_id": emp.id,
                        "kind": line.kind,
                        "name": line.name,
                        "owner_id": owner.id,
                        "due_date": due,
                        "origin": "gpec",
                        "theme_id": line.theme_id.id,
                    }
                )
            elif line.kind in ("financial", "recognition"):
                if line.activity_done:
                    continue
                user = (
                    self._his_holder_not(("director",), emp)
                    if self.director_run
                    else self._his_holder_not(("head",), emp)
                )
                label = dict(line._fields["kind"]._description_selection(user._his_lang_env())).get(line.kind)
                # Sur la ligne (que le responsable ne lit pas), pas sur la fiche du departement.
                line.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=user._his_lang_env()._(
                        "Apply the incentive decided for %(employee)s: %(kind)s", employee=emp.name, kind=label
                    ),
                    user_id=user.id,
                    date_deadline=due,
                )
                line.activity_done = True
            elif line.kind == "non_renewal":
                line.review_id.non_renewal_approved = True
        for decision in self.decision_ids.filtered(lambda d: not d.routed):
            decision._his_route(today)
        return True

    def action_open_return(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.gpec.sheet.return",
            "view_mode": "form",
            "target": "new",
            "context": {"default_sheet_id": self.id},
        }

    # --- Gardes ---------------------------------------------------------------------

    def write(self, vals):
        # Les decisions s'enregistrent par le parent (client web) : chacune se garde elle-meme.
        keys = set(vals) - {"decision_ids"}
        if not self.env.su and keys:
            for sheet in self:
                if keys - {"calibration_date", "calibration_notes"} or not (
                    sheet.state in ("prepare", "calibration") and sheet._his_can("prepare")
                ):
                    raise AccessError(_("This GPEC sheet is not yours to change at this step."))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("GPEC sheets are created by preparing the campaign."))
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_never_by_hand(self):
        if not self.env.su:
            raise AccessError(_("A GPEC sheet is removed with its campaign."))

    def action_open_reviews(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_gpec.action_his_gpec_review")
        action.update({"domain": [("sheet_id", "=", self.id)], "context": {"default_sheet_id": self.id}})
        return action


class HisHrGpecDecision(models.Model):
    """Decision du Directeur pour un departement (GPEC Δ9)."""

    _name = "his.hr.gpec.decision"
    _description = "GPEC Department Decision"
    _order = "sheet_id, id"

    sheet_id = fields.Many2one("his.hr.gpec.sheet", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="sheet_id.company_id", store=True)
    kind = fields.Selection(DECISION_KINDS, required=True, default="recruitment")
    name = fields.Char(string="Description", required=True)
    job_id = fields.Many2one("hr.job", string="Job Position")
    headcount = fields.Integer(default=1)
    theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    routed = fields.Boolean(readonly=True, copy=False)
    training_need_id = fields.Many2one("his.hr.training.need", readonly=True, copy=False)
    plan_line_id = fields.Many2one("his.hr.headcount.plan", string="Headcount Plan Line", readonly=True, copy=False)

    @api.constrains("kind", "job_id", "theme_id", "headcount")
    def _check_kind(self):
        for rec in self:
            if rec.kind == "recruitment" and not rec.job_id:
                raise UserError(_("A recruitment decision names the job."))
            if rec.kind == "training" and not rec.theme_id:
                raise UserError(_("A training decision names the theme."))
            if rec.kind in ("recruitment", "training") and rec.headcount < 1:
                raise UserError(_("The headcount is at least 1."))

    def _his_route(self, today):
        """Recrutement -> plan d'effectifs N+1 (cible totale) + tache de demande de poste ;
        formation -> besoin du departement ; le reste -> tache a Talent (ou au Directeur)."""
        self.ensure_one()
        sheet = self.sheet_id
        if self.kind == "recruitment":
            Plan = self.env["his.hr.headcount.plan"].sudo()
            year = sheet.campaign_id.year + 1
            holders = self.env["hr.employee"].sudo().search_count([("job_id", "=", self.job_id.id)])
            line = Plan.search([("job_id", "=", self.job_id.id), ("year", "=", year)], limit=1)
            if line:
                line.planned = max(line.planned, holders) + self.headcount
            else:
                line = Plan.create({"job_id": self.job_id.id, "year": year, "planned": holders + self.headcount})
            self.plan_line_id = line
            user = sheet.manager_user_id or sheet._his_actor("decide" if sheet.director_run else "prepare")
            start = sheet.company_id.his_hr_request_window_start
            deadline = start if start and start > today else today + relativedelta(days=30)
            sheet._his_task(
                user,
                user._his_lang_env()._(
                    "File the job request for %(job)s (%(n)s, planned by the Director) when the yearly window opens",
                    job=self.job_id.name,
                    n=self.headcount,
                ),
                deadline,
            )
        elif self.kind == "training":
            self.training_need_id = (
                self.env["his.hr.training.need"]
                .sudo()
                .create(
                    {
                        "name": self.name,
                        "department_id": sheet.department_id.id,
                        "headcount": self.headcount,
                        "theme_id": self.theme_id.id,
                        "source": "gpec",
                        "company_id": sheet.company_id.id,
                    }
                )
            )
        else:
            user = sheet._his_actor("decide" if sheet.director_run else "prepare")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC decision for %(sheet)s: %(name)s", sheet=sheet.name, name=self.name),
                today + relativedelta(days=30),
            )
        self.routed = True

    def _his_guard(self):
        if self.env.su:
            return
        for rec in self:
            sheet = rec.sheet_id
            if sheet.state != "decision" or not sheet._his_can("decide"):
                raise AccessError(_("The Director writes the department decisions at the decision step."))

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        recs._his_guard()
        return recs

    def write(self, vals):
        self._his_guard()
        return super().write(vals)

    def unlink(self):
        self._his_guard()
        return super().unlink()


class HisHrGpecSheetReturn(models.TransientModel):
    _name = "his.hr.gpec.sheet.return"
    _description = "Return a GPEC Sheet to Calibration"

    sheet_id = fields.Many2one("his.hr.gpec.sheet", required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.sheet_id.action_return(self.reason)
        return {"type": "ir.actions.act_window_close"}
