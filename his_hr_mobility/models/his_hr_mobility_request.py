import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.common import param
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

KINDS = [("promotion", "Promotion"), ("transfer", "Transfer"), ("job_change", "Job Change")]
ORIGINS = [
    ("employee", "Employee"),
    ("manager", "Manager"),
    ("talent", "Talent Acquisition"),
    ("suggestion", "Smart Matching"),
    ("retention", "Retention"),
]
STATES = [
    ("draft", "Draft"),
    ("interest", "Awaiting the Employee"),
    ("study", "Study"),
    ("opinions", "Managers' Opinions"),
    ("proposal", "Proposal"),
    ("director", "Awaiting Director"),
    ("approved", "Amendment Sent"),
    ("signed", "Amendment Signed"),
    ("done", "Done"),
    ("refused", "Refused"),
    ("cancelled", "Cancelled"),
]
CLOSED_STATES = ("done", "refused", "cancelled")
# Ce que la personne qui demande ecrit, sur son brouillon seulement. Le salarie
# concerne se choisit a la creation, ou est verifie le « soi-meme ou son equipe ».
REQUESTER_FIELDS = {"kind", "target_job_id", "target_department_id", "motivation", "wished_date"}
# Talent ajuste en plus le responsable d'accueil et motive une anciennete courte,
# jusqu'a la demande d'avis : ensuite les responsables consultes sont fixes.
TALENT_FIELDS = REQUESTER_FIELDS | {"target_manager_id", "seniority_override_reason"}
TALENT_STATES = ("draft", "interest", "study")
HR_GROUPS = "his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director"


class HisHrMobilityRequest(models.Model):
    """Une demande de mobilite interne (W2-09) : promotion, mutation ou
    changement de poste, de la demande a l'application le jour d'effet."""

    _name = "his.hr.mobility.request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Internal Mobility Request"
    _order = "id desc"

    # Le salarie qui ouvre une demande la fait pour lui-meme : la fiche part de son nom
    # (un responsable ou Talent choisit la personne).
    employee_id = fields.Many2one(
        "hr.employee", required=True, index=True, tracking=True, default=lambda self: self._his_default_employee()
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    kind = fields.Selection(KINDS, required=True, default="transfer", tracking=True)
    origin = fields.Selection(ORIGINS, required=True, default="employee", readonly=True)
    requester_id = fields.Many2one("res.users", readonly=True, default=lambda self: self.env.user)
    current_job_id = fields.Many2one("hr.job", string="Current Job Position", readonly=True)
    current_department_id = fields.Many2one("hr.department", string="Current Department", readonly=True)
    current_manager_id = fields.Many2one("hr.employee", string="Current Manager", readonly=True)
    target_job_id = fields.Many2one("hr.job", string="Target Job Position", tracking=True)
    target_department_id = fields.Many2one(
        "hr.department",
        string="Target Department",
        compute="_compute_target_department_id",
        store=True,
        readonly=False,
        compute_sudo=True,
        tracking=True,
    )
    target_manager_id = fields.Many2one(
        "hr.employee",
        string="Receiving Manager",
        compute="_compute_target_manager_id",
        store=True,
        readonly=False,
        compute_sudo=True,
    )
    motivation = fields.Text()
    wished_date = fields.Date()
    # L'etude reste a Talent et au directeur : un responsable ne voit que le resume et son avis.
    seniority_months = fields.Integer(compute="_compute_study", compute_sudo=True, groups=HR_GROUPS)
    seniority_known = fields.Boolean(compute="_compute_study", compute_sudo=True, groups=HR_GROUPS)
    matching_score = fields.Integer(compute="_compute_study", compute_sudo=True, groups=HR_GROUPS)
    seniority_override_reason = fields.Text(string="Why Below the Minimum Seniority", groups=HR_GROUPS, tracking=True)
    # Un one2many n'est pas filtre par les regles : la liste complete reste a
    # Talent et au directeur, chaque responsable ne recoit que son avis.
    opinion_ids = fields.One2many("his.hr.mobility.opinion", "request_id", string="Opinions", groups=HR_GROUPS)
    his_my_opinion_ids = fields.Many2many(
        "his.hr.mobility.opinion",
        compute="_compute_his_my_opinion_ids",
        string="My Opinion",
        groups="his_hr_dossier.group_hr_team_manager",
    )
    effective_date = fields.Date(readonly=True, tracking=True)
    proposed_wage = fields.Monetary(readonly=True, groups=HR_GROUPS)
    trial_period = fields.Integer(string="Trial Period (months)", readonly=True, groups=HR_GROUPS)
    wage_note = fields.Text(string="Why Outside the Salary Grid", readonly=True, groups=HR_GROUPS)
    refusal_reason = fields.Text(string="Answer", readonly=True)
    decided_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    decided_on = fields.Date(readonly=True, copy=False)
    ack_id = fields.Many2one("his.hr.acknowledgement", string="Amendment", readonly=True, copy=False, groups=HR_GROUPS)
    development_action_id = fields.Many2one("his.hr.development.action", readonly=True, copy=False, groups=HR_GROUPS)
    suggestion_id = fields.Many2one("his.hr.mobility.suggestion", readonly=True, copy=False, groups=HR_GROUPS)
    job_request_id = fields.Many2one(
        "his.hr.job.request", string="Vacated Position Request", readonly=True, copy=False, groups=HR_GROUPS
    )
    due_date = fields.Date(readonly=True, copy=False)
    reminded = fields.Boolean(readonly=True, copy=False)
    escalated = fields.Boolean(readonly=True, copy=False)
    late_alerted = fields.Boolean(readonly=True, copy=False)
    state = fields.Selection(STATES, default="draft", required=True, readonly=True, tracking=True, copy=False)
    his_my_opinion_pending = fields.Boolean(compute="_compute_his_mine")
    his_is_mine = fields.Boolean(compute="_compute_his_mine")
    his_is_talent = fields.Boolean(compute="_compute_his_mine")

    def _his_default_employee(self):
        user = self.env.user
        if (
            self.env.su
            or user.has_group("his_hr_dossier.group_hr_team_manager")
            or user.has_group("his_hr_dossier.group_hr_talent")
        ):
            return False
        return user.employee_id

    @api.depends("employee_id", "kind")
    def _compute_display_name(self):
        labels = dict(self._fields["kind"]._description_selection(self.env))
        for req in self:
            req.display_name = "%s: %s" % (labels.get(req.kind, ""), req.employee_id.sudo().name or "")

    @api.depends("target_job_id", "kind", "employee_id")
    def _compute_target_department_id(self):
        # Hors mutation, le departement suit le poste vise.
        for req in self:
            if req.kind != "transfer" and req.target_job_id:
                req.target_department_id = req.target_job_id.department_id or req.employee_id.department_id
            else:
                req.target_department_id = req.target_department_id

    @api.depends("target_department_id")
    def _compute_target_manager_id(self):
        for req in self:
            req.target_manager_id = req.target_department_id.manager_id

    @api.depends("employee_id", "target_job_id")
    def _compute_study(self):
        today = fields.Date.context_today(self)
        for req in self:
            first = req.employee_id._get_first_contract_date() if req.employee_id else False
            delta = relativedelta(today, first) if first and first <= today else None
            req.seniority_months = delta.years * 12 + delta.months if delta else 0
            req.seniority_known = bool(first)
            req.matching_score = req.target_job_id._his_matching_score(req.employee_id) if req.target_job_id else 0

    def _compute_his_mine(self):
        talent = self._his_is_talent()
        for req in self:
            req.his_is_talent = talent
            sreq = req.sudo()
            req.his_is_mine = sreq.employee_id.user_id == self.env.user
            req.his_my_opinion_pending = bool(
                sreq.state == "opinions"
                and sreq.opinion_ids.filtered(lambda o: o.user_id == self.env.user and o.state == "pending")
            )

    def _compute_his_my_opinion_ids(self):
        for req in self:
            req.his_my_opinion_ids = req.sudo().opinion_ids.filtered(lambda o: o.user_id == self.env.user).ids

    # --- Qui peut quoi ----------------------------------------------------------

    def _his_is(self, xmlid):
        return self.env.su or self.env.user.has_group(xmlid)

    def _his_is_talent(self):
        return self._his_is("his_hr_dossier.group_hr_talent")

    def _his_check_talent(self):
        if not self._his_is_talent():
            raise AccessError(_("Only Talent Acquisition runs this step of a mobility request."))

    def _his_check_requester(self):
        """La personne concernee, qui a demande, ou Talent."""
        for req in self:
            sreq = req.sudo()
            if not (
                self._his_is_talent() or sreq.requester_id == self.env.user or sreq.employee_id.user_id == self.env.user
            ):
                raise AccessError(_("Only the employee, the requester or Talent Acquisition acts on this request."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            talent = self._his_is_talent()
            allowed = TALENT_FIELDS if talent else REQUESTER_FIELDS
            Employee = self.env["hr.employee"].sudo()
            for vals in vals_list:
                if not talent:
                    vals.pop("target_manager_id", None)
                if set(vals) - allowed - {"employee_id", "company_id"}:
                    raise AccessError(_("A mobility request starts as a draft: the rest follows its buttons."))
                employee = Employee.browse(vals.get("employee_id"))
                if talent:
                    vals["origin"] = "talent"
                elif employee and employee.user_id == self.env.user:
                    vals["origin"] = "employee"
                elif employee and employee.parent_id.user_id == self.env.user:
                    vals["origin"] = "manager"
                else:
                    raise AccessError(_("You can only request a mobility for yourself or a member of your team."))
                vals["requester_id"] = self.env.uid
        for vals in vals_list:
            if not vals.get("target_department_id"):
                # Vide : le departement suit le poste vise (calcul).
                vals.pop("target_department_id", None)
            if vals.get("employee_id"):
                # La societe suit le salarie, jamais l'appelant (relecture I1).
                company = self.env["hr.employee"].sudo().browse(vals["employee_id"]).company_id
                vals["company_id"] = company.id or self.env.company.id
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            vals = dict(vals)
            talent = self._his_is_talent()
            if not talent:
                vals.pop("target_manager_id", None)
            keys = {k for k in vals if not k.startswith(("message_", "activity_"))}
            allowed, states = (TALENT_FIELDS, TALENT_STATES) if talent else (REQUESTER_FIELDS, ("draft",))
            if keys - allowed or any(req.state not in states for req in self):
                raise UserError(_("A mobility request only changes through its buttons."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if not self.env.su and self.filtered(lambda r: r.state != "draft"):
            raise UserError(_("Only a draft mobility request can be deleted: cancel it instead."))

    # --- Outils -------------------------------------------------------------------

    def _his_task(self, user, summary, date_deadline=None):
        if user:
            self.sudo().activity_schedule(
                "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date_deadline
            )

    def _his_close_tasks(self, user=None):
        acts = self.sudo().activity_ids
        if user:
            acts = acts.filtered(lambda a: a.user_id == user)
        acts.action_feedback()

    def _his_role(self, role):
        return self.company_id._his_hr_user(role)

    def _his_employee_lang_env(self):
        user = self.employee_id.sudo().user_id
        return user._his_lang_env() if user else self.env

    def _his_notify_employee(self, body):
        """Le salarie recoit la reponse dans sa langue (lien vers sa demande)."""
        for req in self.sudo():
            partner = req.employee_id.user_id.partner_id or req.employee_id.work_contact_id
            if partner:
                subject = req.with_env(req._his_employee_lang_env()).display_name
                req.message_notify(partner_ids=partner.ids, body=body, subject=subject)

    def _his_set_due(self, days, state):
        self.sudo().write(
            {
                "state": state,
                "due_date": fields.Date.context_today(self) + timedelta(days=days),
                "reminded": False,
                "escalated": False,
            }
        )

    # --- Demande -------------------------------------------------------------------

    def action_submit(self):
        today = fields.Date.context_today(self)
        self._his_check_requester()
        for req in self.filtered(lambda r: r.state == "draft"):
            if req.kind in ("promotion", "job_change") and not req.target_job_id:
                raise UserError(_("Choose the target job position of a promotion or a job change."))
            if not req.target_department_id:
                raise UserError(_("Choose the target department of the transfer."))
            company = req.company_id
            if req.origin in ("employee", "manager") and not company._his_mobility_window_open(today):
                raise UserError(
                    _(
                        "Mobility requests are accepted from %(start)s to %(end)s.",
                        start=company.his_hr_mobility_window_start or "-",
                        end=company.his_hr_mobility_window_end or "-",
                    )
                )
            req._his_to_study()

    def _his_to_study(self):
        """Photo du poste actuel, puis l'etude de Talent dans un delai."""
        for req in self.sudo():
            emp = req.employee_id
            req.write(
                {
                    "current_job_id": emp.job_id.id,
                    "current_department_id": emp.department_id.id,
                    "current_manager_id": emp.parent_id.id,
                }
            )
            req._his_set_due(param(self.env, "mobility_study_days", 5), "study")
            talent = req._his_role("talent")
            req._his_task(
                talent,
                talent._his_lang_env()._("Study the mobility request: %s", req.display_name),
                req.due_date,
            )

    def action_cancel(self):
        for req in self:
            if req.state in CLOSED_STATES:
                continue
            if not self._his_is_talent():
                req._his_check_requester()
                if req.state not in ("draft", "interest", "study"):
                    raise AccessError(_("Under study, only Talent Acquisition cancels the request."))
            sreq = req.sudo()
            sreq.ack_id._his_cancel_pending()
            sreq.suggestion_id.filtered(lambda s: s.state == "proposed").write({"state": "dismissed"})
            sreq.state = "cancelled"
            req._his_close_tasks()

    # --- Proposition issue du Smart Matching -------------------------------------

    def action_accept_interest(self):
        for req in self.filtered(lambda r: r.state == "interest"):
            req._his_check_requester()
            req._his_close_tasks()
            req._his_to_study()

    def action_decline_interest(self):
        for req in self.filtered(lambda r: r.state == "interest"):
            req._his_check_requester()
            req.sudo().suggestion_id.write({"state": "dismissed"})
            req.sudo().state = "cancelled"
            req._his_close_tasks()
            talent = req._his_role("talent")
            req._his_task(talent, talent._his_lang_env()._("%s declined the proposed mobility", req.display_name))

    # --- Etude et avis -----------------------------------------------------------------

    def action_ask_opinions(self):
        self._his_check_talent()
        minimum = param(self.env, "mobility_min_seniority_months", 12)
        Opinion = self.env["his.hr.mobility.opinion"].sudo()
        for req in self.sudo().filtered(lambda r: r.state == "study"):
            if not req.seniority_known and not (req.seniority_override_reason or "").strip():
                raise UserError(
                    _(
                        "The seniority of %(name)s is unknown (no contract start date): write why the study goes on.",
                        name=req.employee_id.name,
                    )
                )
            if req.seniority_months < minimum and not (req.seniority_override_reason or "").strip():
                raise UserError(
                    _(
                        "%(name)s has %(months)s months of seniority, below the minimum of %(min)s: "
                        "write why the study goes on.",
                        name=req.employee_id.name,
                        months=req.seniority_months,
                        min=minimum,
                    )
                )
            req._his_close_tasks()
            due = fields.Date.context_today(self) + timedelta(days=param(self.env, "mobility_opinion_days", 3))
            users = {}
            for role, manager in (("current", req.current_manager_id), ("receiving", req.target_manager_id)):
                user = manager.user_id
                if user and user.active and user not in users and manager != req.employee_id:
                    users[user] = role
            if not users:
                req._his_to_proposal()
                continue
            req.write({"state": "opinions"})
            for user, role in users.items():
                Opinion.create({"request_id": req.id, "user_id": user.id, "role": role, "due_date": due})
                req._his_task(
                    user,
                    user._his_lang_env()._("Give your opinion on the mobility request: %s", req.display_name),
                    due,
                )

    def action_skip_opinions(self, reason):
        """Un avis qui ne vient pas (absence, depart) ne bloque pas la demande :
        Talent continue, motif ecrit sur chaque avis manquant (relecture I2)."""
        self._his_check_talent()
        if not (reason or "").strip():
            raise UserError(_("Write why the study goes on without these opinions."))
        for req in self.sudo().filtered(lambda r: r.state == "opinions"):
            for op in req.opinion_ids.filtered(lambda o: o.state == "pending"):
                op.write({"state": "skipped", "comment": reason})
                req._his_close_tasks(op.user_id)
            req._his_to_proposal()

    def _his_to_proposal(self):
        for req in self.sudo():
            req._his_set_due(param(self.env, "mobility_study_days", 5), "proposal")
            talent = req._his_role("talent")
            req._his_task(
                talent,
                talent._his_lang_env()._("Record your proposal on the mobility request: %s", req.display_name),
                req.due_date,
            )

    # --- Proposition, refus, decision ---------------------------------------------------

    def _his_salary_grid(self):
        job = self.target_job_id or self.current_job_id
        return self.env["his.hr.salary.grid"].sudo().search([("job_id", "=", job.id)], limit=1) if job else False

    def action_propose(self, effective_date, proposed_wage=0, trial_period=0, wage_note=False):
        self._his_check_talent()
        today = fields.Date.context_today(self)
        effective_date = fields.Date.to_date(effective_date)
        for req in self.sudo():
            if req.state != "proposal":
                raise UserError(_("%s is not waiting for a proposal.", req.display_name))
            if not effective_date or effective_date <= today:
                raise UserError(_("The effective date must be after today: the amendment is signed before it."))
            grid = req._his_salary_grid()
            if (
                grid
                and proposed_wage
                and not grid.wage_min <= proposed_wage <= grid.wage_max
                and not (wage_note or "").strip()
            ):
                raise UserError(
                    _(
                        "The wage is outside the salary grid (%(min)s - %(max)s): write why.",
                        min=grid.wage_min,
                        max=grid.wage_max,
                    )
                )
            req._his_close_tasks()
            req.write(
                {
                    "effective_date": effective_date,
                    "proposed_wage": proposed_wage,
                    "trial_period": trial_period,
                    "wage_note": wage_note,
                }
            )
            req._his_set_due(param(self.env, "director_decision_days", 30), "director")
            director = req._his_role("director")
            req._his_task(
                director,
                director._his_lang_env()._("Decide on the mobility request: %s", req.display_name),
                req.due_date,
            )

    def action_refuse(self, reason, action_vals=None):
        """Refus motive (Talent a l'etude, ou directeur) : la reponse au salarie
        et une action de developpement (W2-09 Δ5)."""
        for req in self:
            director = req.state == "director" and self._his_is("his_hr_dossier.group_hr_director")
            if not (director or (self._his_is_talent() and req.state in ("study", "opinions", "proposal", "director"))):
                raise AccessError(_("Only Talent Acquisition, or the director at the decision, refuses a request."))
            if not (reason or "").strip():
                raise UserError(_("Write the reason: the employee receives it."))
            sreq = req.sudo()
            vals = dict(action_vals or {})
            action = (
                self.env["his.hr.development.action"]
                .sudo()
                .create(
                    {
                        "employee_id": sreq.employee_id.id,
                        "kind": vals.get("kind") or "other",
                        "name": vals.get("name") or _("Development after the mobility request %s", sreq.display_name),
                        "theme_id": vals.get("theme_id"),
                        "due_date": vals.get("due_date"),
                        "owner_id": sreq._his_role("talent").id,
                        "origin": "mobility",
                    }
                )
            )
            sreq._his_close_tasks()
            sreq.write(
                {
                    "state": "refused",
                    "refusal_reason": reason,
                    "decided_by_id": self.env.uid,
                    "decided_on": fields.Date.context_today(self),
                    "development_action_id": action.id,
                }
            )
            req._his_notify_employee(
                sreq._his_employee_lang_env()._(
                    "Your mobility request was not accepted. Reason: %(reason)s. "
                    "A development action follows: %(action)s.",
                    reason=reason,
                    action=action.name,
                )
            )

    def action_approve(self):
        if not self._his_is("his_hr_dossier.group_hr_director"):
            raise AccessError(_("Only the Executive Director decides a mobility request."))
        for req in self.sudo().filtered(lambda r: r.state == "director"):
            if req.effective_date <= fields.Date.context_today(self):
                raise UserError(
                    _("The effective date of %s has passed: Talent Acquisition sets a new one first.", req.display_name)
                )
            req._his_close_tasks()
            req.write(
                {"state": "approved", "decided_by_id": self.env.uid, "decided_on": fields.Date.context_today(self)}
            )
            req._his_send_amendment()

    def _his_send_amendment(self):
        for req in self.sudo():
            report = "his_hr_mobility.report_mobility_amendment"
            ack = self.env["his.hr.acknowledgement"]._his_request(
                req, self.env.ref(report).name, report, req.employee_id
            )
            # Signe la veille au plus tard : pas d'effet avant la signature.
            ack.sudo().expires_on = req.effective_date - timedelta(days=1)
            req.write({"ack_id": ack.id, "late_alerted": False})

    def _his_on_acknowledged(self, ack):
        for req in self.sudo().filtered(lambda r: r.ack_id == ack and r.state == "approved"):
            req.state = "signed"

    def action_change_date(self, effective_date):
        """Avenant non signe a temps : Talent choisit une autre date, un nouvel avenant part."""
        self._his_check_talent()
        effective_date = fields.Date.to_date(effective_date)
        if not effective_date or effective_date <= fields.Date.context_today(self):
            raise UserError(_("The effective date must be after today: the amendment is signed before it."))
        for req in self.sudo().filtered(lambda r: r.state == "director"):
            req.effective_date = effective_date
        for req in self.sudo().filtered(lambda r: r.state == "approved" or (r.state == "signed" and r.late_alerted)):
            req.ack_id._his_cancel_pending()
            req._his_close_tasks()
            req.write({"effective_date": effective_date, "state": "approved"})
            req._his_send_amendment()

    def _his_wizard(self, mode, title):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": "his.hr.mobility.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id, "default_mode": mode},
        }

    def action_his_open_opinion(self):
        return self._his_wizard("opinion", _("Your Opinion"))

    def action_his_open_propose(self):
        return self._his_wizard("propose", _("Proposal to the Director"))

    def action_his_open_refuse(self):
        return self._his_wizard("refuse", _("Refuse the Request"))

    def action_his_open_skip(self):
        return self._his_wizard("skip", _("Go On Without the Missing Opinions"))

    def action_his_open_change_date(self):
        return self._his_wizard("date", _("New Effective Date"))

    # --- Jour d'effet -----------------------------------------------------------------

    def _his_apply(self):
        """Le jour d'effet : poste, departement, salaire et responsable ensemble,
        les droits du nouveau poste, l'historique, l'avenant au dossier et le
        poste libere rendu aux demandes de poste (W2-09 Δ7)."""
        labels = dict(self._fields["kind"]._description_selection(self.env))
        for req in self.sudo().filtered(lambda r: r.state == "signed"):
            emp = req.employee_id
            if emp.version_ids.filtered(lambda v, day=req.effective_date: v.date_version > day):
                # Une version deja datee plus tard reprendrait l'ancien poste a sa date (relecture M4).
                raise UserError(_("%s already has a contract version dated after the effective date.", emp.name))
            vals = {"job_id": (req.target_job_id or emp.job_id).id, "department_id": req.target_department_id.id}
            if req.proposed_wage:
                vals["wage"] = req.proposed_wage
            version = emp.create_version(dict(vals, date_version=req.effective_date))
            # create_version rend la version existante sans l'ecrire si la date est deja prise
            version.write(vals)
            if emp.current_version_id != version:
                raise UserError(_("The new contract version of %s is not the current one yet.", emp.name))
            # Sans responsable d'accueil (ou promu a sa tete) : celui du departement parent,
            # jamais l'ancien responsable, qui garderait l'equipe (relecture M3).
            manager = req.target_manager_id
            if not manager or manager == emp:
                manager = req.target_department_id.parent_id.manager_id
            if manager != emp:
                emp.parent_id = manager
            emp._his_appliquer_roles_du_poste()
            old = req.current_job_id.name or req.current_department_id.name or ""
            new = req.target_job_id.name or req.target_department_id.name or ""
            self.env["hr.resume.line"].create(
                {
                    "employee_id": emp.id,
                    "name": "%s: %s → %s" % (labels[req.kind], old, new),
                    "date_start": req.effective_date,
                    "line_type_id": self.env.ref("hr_skills.resume_type_experience").id,
                }
            )
            ack = req.ack_id
            self.env["his.hr.document"].create(
                {
                    "employee_id": emp.id,
                    "type_id": self.env.ref("his_hr_mobility.doc_type_mobility_amendment").id,
                    "file": ack.paper_scan if ack.state == "paper" else ack.document,
                    "file_name": ack.document_name,
                    "state": "uploaded",
                }
            )
            req.write({"state": "done", "job_request_id": req._his_vacated_request().id})

    def _his_vacated_request(self):
        """Poste libere → campagne de demandes de poste : un brouillon pour
        l'ancien responsable, a soumettre ou annuler."""
        self.ensure_one()
        if not self.current_job_id:
            return self.env["his.hr.job.request"]
        requester = self.current_manager_id.user_id.filtered("active") or self._his_role("head")
        job_request = (
            self.env["his.hr.job.request"]
            .sudo()
            .create(
                {
                    "job_title": self.current_job_id.name,
                    "job_id": self.current_job_id.id,
                    "department_id": self.current_department_id.id,
                    "reason": "replacement",
                    "requester_id": requester.id,
                    "company_id": self.company_id.id,
                }
            )
        )
        job_request._his_task(
            requester,
            requester._his_lang_env()._(
                "Position released by %(employee)s (%(job)s): submit or cancel the job request",
                employee=self.employee_id.name,
                job=self.current_job_id.name,
            ),
        )
        return job_request

    # --- Echeances (cron quotidien) ----------------------------------------------------

    @api.model
    def _cron_his_mobility(self, today=None):
        # La date du coeur : c'est elle qui fait d'une version la version courante.
        today = today or fields.Date.today()
        steps = [
            (
                [("state", "in", ("study", "proposal", "director", "interest")), ("due_date", "!=", False)],
                lambda r: r._his_deadline(today),
            ),
            ([("state", "=", "signed"), ("effective_date", "<=", today), ("late_alerted", "=", False)], "_his_apply"),
            ([("state", "=", "approved"), ("effective_date", "<=", today), ("late_alerted", "=", False)], "_his_late"),
        ]
        for domain, step in steps:
            for req in self.sudo().search(domain):
                try:
                    with self.env.cr.savepoint():
                        step(req) if callable(step) else getattr(req, step)()
                except Exception:  # pylint: disable=broad-exception-caught
                    _logger.exception("Mobility request %s: deadline step failed", req.id)
                    if step == "_his_apply" and not req.escalated:
                        talent = req._his_role("talent")
                        req._his_task(
                            talent,
                            talent._his_lang_env()._(
                                "The position change of %s could not be applied: check the contract versions",
                                req.display_name,
                            ),
                        )
                        req.escalated = True
        self.env["his.hr.mobility.opinion"]._his_cron_deadlines(today)
        self.env["hr.job"]._his_cron_suggestions()

    def _his_deadline(self, today):
        self.ensure_one()
        if self.state == "interest":
            if self.due_date < today:
                self.suggestion_id.write({"state": "dismissed"})
                self.state = "cancelled"
                self._his_close_tasks()
                talent = self._his_role("talent")
                self._his_task(
                    talent, talent._his_lang_env()._("No answer to the proposed mobility: %s", self.display_name)
                )
            return
        if self.state == "director":
            owner, remind_on = (
                self._his_role("director"),
                self.due_date - timedelta(days=param(self.env, "director_reminder_days", 7)),
            )
        else:
            owner, remind_on = self._his_role("talent"), self.due_date
        if not self.reminded and remind_on <= today:
            self._his_task(
                owner,
                owner._his_lang_env()._(
                    "Reminder: the mobility request %(name)s is due on %(date)s",
                    name=self.display_name,
                    date=fields.Date.to_string(self.due_date),
                ),
                self.due_date,
            )
            self.reminded = True
        late = self.due_date <= today if self.state == "director" else self.due_date < today
        if not self.escalated and late:
            head = self._his_role("head")
            self._his_task(head, head._his_lang_env()._("Mobility request overdue: %s", self.display_name))
            self.escalated = True

    def _his_late(self):
        """Jour d'effet atteint sans avenant signe : rien ne change, Talent et
        la Responsable RH choisissent une autre date ou annulent."""
        for req in self:
            for user in req._his_role("talent") | req._his_role("head"):
                req._his_task(
                    user,
                    user._his_lang_env()._(
                        "Amendment not signed for %s: change the effective date or cancel", req.display_name
                    ),
                )
            req.late_alerted = True
