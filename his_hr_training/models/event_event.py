import base64
import logging
from datetime import timedelta
from urllib.parse import quote_plus

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang_id
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import param
from .his_hr_training_document import DOC_KINDS

STATES = [
    ("draft", "Draft"),
    ("documents", "Documents"),
    ("exception", "Exception"),
    ("ready", "Ready"),
    ("confirmed", "Confirmed"),
    ("done", "Done"),
    ("closed", "Closed"),
    ("refused", "Refused"),
    ("cancelled", "Cancelled"),
]
BEFORE_DONE = ("draft", "documents", "exception", "ready", "confirmed")
# Champs du circuit : ecrits par les boutons (en sudo), jamais par l'ecran ni par RPC.
SUDO_ONLY_FIELDS = {
    "his_exception_due",
    "his_exception_head_by_id",
    "his_exception_director_by_id",
    "his_exception_reminded",
    "his_exception_escalated",
    "his_refusal_reason",
    "his_order_id",
    "his_order_due",
    "his_order_reminded",
    "his_order_escalated",
    "his_invited_on",
    "his_j1_sent",
    "his_evaluations_sent",
    "his_report_file",
    "his_report_file_name",
}
# Ce que la verification des pieces a approuve (plan, budget) : fige ensuite.
LOCKED_AFTER_CHECK = {"his_cost", "his_plan_line_id", "his_provider_id", "his_provider_kind"}
_logger = logging.getLogger(__name__)
REPORT_READERS = "his_hr_dossier.group_hr_training,his_hr_dossier.group_hr_head,his_hr_dossier.group_hr_director"
PROVIDER_KINDS = [("school", "Approved School"), ("htc", "HTC (internal)"), ("inhouse", "In-house (no cost)")]


class EventEvent(models.Model):
    """Une session de formation est un evenement de type « Training », a cote
    de l'integration (vague 1) : meme moteur, memes salles."""

    _inherit = "event.event"

    his_room_id = fields.Many2one("his.hr.training.room", string="Room", index="btree_not_null")
    his_is_training = fields.Boolean(compute="_compute_his_is_training", store=True)
    his_plan_line_id = fields.Many2one("his.hr.training.plan.line", string="Plan Line", index="btree_not_null")
    his_theme_id = fields.Many2one("his.hr.training.theme", string="Theme")
    his_provider_kind = fields.Selection(PROVIDER_KINDS, string="Provider Kind")
    his_provider_id = fields.Many2one("res.partner", string="Provider")
    his_trainer_id = fields.Many2one("res.partner", string="Trainer")
    his_currency_id = fields.Many2one("res.currency", compute="_compute_his_currency_id", string="Training Currency")
    his_cost = fields.Monetary(string="Cost (excl. tax)", currency_field="his_currency_id")
    his_training_state = fields.Selection(
        STATES, string="Training Status", default="draft", required=True, readonly=True, copy=False, tracking=True
    )
    his_document_ids = fields.One2many("his.hr.training.document", "event_id", string="Documents")
    his_missing_documents = fields.Text(compute="_compute_his_missing_documents")
    his_exception_reasons = fields.Text(compute="_compute_his_exception_reasons")
    his_exception_due = fields.Datetime(string="Exception Due", readonly=True, copy=False)
    his_exception_head_by_id = fields.Many2one("res.users", string="Approved by HR Manager", readonly=True, copy=False)
    his_exception_director_by_id = fields.Many2one(
        "res.users", string="Approved by Director", readonly=True, copy=False
    )
    his_exception_reminded = fields.Boolean(readonly=True, copy=False)
    his_exception_escalated = fields.Boolean(readonly=True, copy=False)
    his_refusal_reason = fields.Text(readonly=True, copy=False)
    his_order_id = fields.Many2one("purchase.order", string="Purchase Order", readonly=True, copy=False)
    his_order_due = fields.Datetime(string="Order Due", readonly=True, copy=False)
    his_order_reminded = fields.Boolean(readonly=True, copy=False)
    his_order_escalated = fields.Boolean(readonly=True, copy=False)
    his_evaluation_survey_id = fields.Many2one(
        "survey.survey",
        string="Evaluation Survey",
        default=lambda self: self.env.ref("his_hr_training.survey_training_evaluation", raise_if_not_found=False),
    )
    his_evaluations_sent = fields.Boolean(readonly=True, copy=False)
    # Notes et remarques libres des participants : un champ a groupes, pas une piece jointe de la session
    # que tout lecteur de la session ouvrirait.
    his_report_file = fields.Binary(
        string="Training Report", attachment=True, readonly=True, copy=False, groups=REPORT_READERS
    )
    his_report_file_name = fields.Char(string="Training Report Name", readonly=True, copy=False)
    his_order_resend = fields.Boolean(
        compute="_compute_his_order_resend", help="The order was returned or cancelled by Finance: send it again."
    )
    his_invited_on = fields.Datetime(string="Invited On", readonly=True, copy=False)
    his_j1_sent = fields.Boolean(readonly=True, copy=False)

    @api.depends("event_type_id")
    def _compute_his_is_training(self):
        training = self.env.ref("his_hr_training.event_type_training", raise_if_not_found=False)
        for event in self:
            event.his_is_training = bool(training) and event.event_type_id == training

    @api.depends("company_id")
    def _compute_his_currency_id(self):
        for event in self:
            event.his_currency_id = (event.company_id or self.env.company).currency_id

    @api.depends("his_document_ids.kind", "his_trainer_id", "his_provider_id", "his_provider_kind", "date_begin")
    def _compute_his_missing_documents(self):
        labels = dict(DOC_KINDS)
        for event in self:
            event.his_missing_documents = ", ".join(str(labels.get(k, k)) for k in event._his_missing_document_kinds())

    @api.depends("his_order_id.state", "his_order_id.his_sent_to_finance_on")
    def _compute_his_order_resend(self):
        for event in self:
            order = event.sudo().his_order_id
            event.his_order_resend = bool(order) and (
                order.state == "cancel" or (order.state in ("draft", "sent") and not order.his_sent_to_finance_on)
            )

    @api.depends("his_plan_line_id", "his_cost", "date_begin")
    def _compute_his_exception_reasons(self):
        for event in self:
            event.his_exception_reasons = "\n".join(event._his_exception_list())

    def _his_records_history(self):
        return super()._his_records_history() or self.his_is_training

    def _his_is_cancelled(self):
        return self.kanban_state == "cancel" or self.his_training_state in ("refused", "cancelled")

    @api.constrains("his_room_id", "date_begin", "date_end", "kanban_state")
    def _check_his_room_overlap(self):
        for event in self.filtered(lambda e: e.his_room_id and not e._his_is_cancelled()):
            others = (
                self.sudo()
                .search(
                    [
                        ("id", "!=", event.id),
                        ("his_room_id", "=", event.his_room_id.id),
                        ("date_begin", "<", event.date_end),
                        ("date_end", ">", event.date_begin),
                    ]
                )
                .filtered(lambda e: not e._his_is_cancelled())
            )
            if others:
                raise ValidationError(
                    _(
                        "%(room)s is already booked by %(other)s at that time.",
                        room=event.his_room_id.name,
                        other=others[0].name,
                    )
                )

    @api.onchange("his_room_id", "seats_max")
    def _onchange_his_room_capacity(self):
        if self.his_room_id.capacity and self.seats_max and self.seats_max > self.his_room_id.capacity:
            return {
                "warning": {
                    "title": _("Room too small"),
                    "message": _(
                        "%(room)s seats %(capacity)s people.",
                        room=self.his_room_id.name,
                        capacity=self.his_room_id.capacity,
                    ),
                }
            }

    # --- Statut -------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su and SUDO_ONLY_FIELDS & set(vals):
                raise UserError(_("These fields are set by the training workflow only."))
            if not self.env.su and vals.get("his_training_state", "draft") != "draft":
                raise UserError(_("The training status changes through its buttons only."))
            if vals.get("his_provider_kind") == "inhouse":
                vals["his_cost"] = 0
            if self._his_training_type_id(vals.get("event_type_id")):
                vals.setdefault("description", False)
        return super().create(vals_list)

    def _his_training_type_id(self, event_type_id=None):
        """Vrai si la session creee est une formation (type donne ou par defaut)."""
        training = self.env.ref("his_hr_training.event_type_training", raise_if_not_found=False)
        return bool(training) and (event_type_id or self.env.context.get("default_event_type_id")) == training.id

    @api.model
    def default_get(self, fields):
        # Le texte de demonstration des evenements (« Join us for this 24 hours Event »)
        # n'est pas un programme de formation.
        res = super().default_get(fields)
        if "description" in res and self._his_training_type_id(res.get("event_type_id")):
            res["description"] = False
        return res

    def write(self, vals):
        if not self.env.su:
            if "his_training_state" in vals:
                raise UserError(_("The training status changes through its buttons only."))
            if SUDO_ONLY_FIELDS & set(vals):
                raise UserError(_("These fields are set by the training workflow only."))
            if LOCKED_AFTER_CHECK & set(vals) and self.filtered(
                lambda e: e.his_is_training and e.his_training_state not in ("draft", "documents")
            ):
                raise UserError(
                    _(
                        "The cost, plan line and provider are fixed once the session is checked: cancel it and start again."
                    )
                )
        if vals.get("his_provider_kind") == "inhouse":
            vals = dict(vals, his_cost=0)
        return super().write(vals)

    @api.onchange("his_provider_kind")
    def _onchange_his_provider_kind(self):
        if self.his_provider_kind == "inhouse":
            self.his_cost = 0
            self.his_provider_id = False

    def _his_set_state(self, state, **vals):
        self.sudo().write(dict(vals, his_training_state=state))

    def get_formview_id(self, access_uid=None):
        """Sans droits Evenements (Directeur, responsables, salaries), une session
        de formation s'ouvre sur sa fiche RH : le formulaire du coeur lit des
        modeles (courriels, questions) qui leur sont fermes."""
        user = self.env["res.users"].browse(access_uid) if access_uid else self.env.user
        if self.sudo().his_is_training and not user.has_group("event.group_event_registration_desk"):
            return self.env.ref("his_hr_training.event_event_view_form_his_session").id
        # La Formation et la Responsable RH ouvrent une session sur la fiche HIS, d'ou qu'elles viennent.
        if self.sudo().his_is_training and (
            user.has_group("his_hr_dossier.group_hr_training") or user.has_group("his_hr_dossier.group_hr_head")
        ):
            return self.env.ref("his_hr_training.event_event_view_form_his_training_session").id
        return super().get_formview_id(access_uid=access_uid)

    @api.model
    def get_views(self, views, options=None):
        """Les ecrans Formation (contexte his_training_view_ref) ouvrent, pour qui
        n'a pas les droits Evenements, la liste et la fiche RH : celles du coeur
        lisent etiquettes, courriels et questions, qui leur sont fermes. Le client
        web ne transmet a get_views que les cles en *_view_ref, d'ou ce nom."""
        if self.env.context.get("his_training_view_ref") and not self.env.user.has_group(
            "event.group_event_registration_desk"
        ):
            light = {
                "list": self.env.ref("his_hr_training.event_event_view_list_his_session").id,
                "form": self.env.ref("his_hr_training.event_event_view_form_his_session").id,
                "calendar": self.env.ref("his_hr_training.event_event_view_calendar_his_room").id,
            }
            # Les vues nommees par l'action (fiche HIS de la Formation) cedent aussi la place.
            views = [[light.get(view_type) or view_id, view_type] for view_id, view_type in views]
        return super().get_views(views, options)

    def _his_is_hr_training(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group("his_hr_dossier.group_hr_training")
            or user.has_group("his_hr_dossier.group_hr_head")
        )

    def _his_check_training_user(self):
        if not self._his_is_hr_training():
            raise AccessError(_("Only HR Training runs training sessions."))

    def _his_task(self, user, summary, date=None):
        self.sudo().activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date
        )

    def _his_company(self):
        return self.company_id or self.env.company

    # --- Pieces du prestataire (W2-07 Δ4) ------------------------------------------

    def _his_missing_document_kinds(self):
        """Pieces exigees (reglage par type de prestataire) encore absentes. Le CV
        du formateur et l'agrement de l'ecole viennent du dossier deja connu :
        envoyes une fois, pas a chaque session."""
        self.ensure_one()
        if not self.his_provider_kind:
            return []
        required = [
            k.strip() for k in param(self.env, "training_docs_%s" % self.his_provider_kind, "").split(",") if k.strip()
        ]
        present = set(self.his_document_ids.filtered("file").mapped("kind"))
        missing = []
        for kind in required:
            if kind == "approval":
                day = self.date_begin.date() if self.date_begin else fields.Date.context_today(self)
                if not (self.his_provider_id and self.his_provider_id._his_training_approval_valid(day)):
                    missing.append(kind)
            elif kind == "trainer_cv":
                if kind not in present and not self.his_trainer_id.sudo().his_trainer_cv:
                    missing.append(kind)
            elif kind not in present:
                missing.append(kind)
        return missing

    def action_his_collect_documents(self):
        self._his_check_training_user()
        for event in self.filtered(lambda e: e.his_training_state == "draft"):
            if not event.his_provider_kind:
                raise UserError(_("Choose the provider kind of %s.", event.name))
            if event.his_provider_kind != "inhouse" and not event.his_provider_id:
                raise UserError(_("Choose the provider of %s.", event.name))
            event._his_set_state("documents")

    def action_his_request_documents(self):
        """Courriel au prestataire : la liste de ce qui manque encore."""
        self._his_check_training_user()
        for event in self:
            missing = event._his_missing_document_kinds()
            partner = event.his_provider_id
            if not missing or not partner.email:
                continue
            lang_env = event.with_context(lang=partner.lang or self.env.lang).env
            kinds = lang_env["his.hr.training.document"]._fields["kind"]._description_selection(lang_env)
            labels = dict(kinds)
            items = Markup("").join(Markup("<li>%s</li>") % labels[k] for k in missing)
            event.sudo().message_post(
                body=Markup("<p>%s</p><ul>%s</ul>")
                % (lang_env._("To prepare the training session %s, please send us:", event.name), items),
                partner_ids=partner.ids,
                subtype_xmlid="mail.mt_comment",
            )

    # --- Plan, budget et exception (W2-07 Δ2) ---------------------------------------

    def _his_plan(self):
        self.ensure_one()
        if self.his_plan_line_id:
            return self.his_plan_line_id.plan_id
        if not self.date_begin:
            return self.env["his.hr.training.plan"]
        return (
            self.env["his.hr.training.plan"]
            .sudo()
            .search([("company_id", "=", self._his_company().id), ("year", "=", self.date_begin.year)], limit=1)
        )

    def _his_exception_list(self):
        """Pourquoi la session sort du plan pre-autorise ; vide si elle y est."""
        self.ensure_one()
        reasons = []
        line = self.his_plan_line_id.sudo()
        plan = self._his_plan().sudo()
        if not line:
            reasons.append(_("The session is not in the training plan."))
        elif line.plan_id.state != "approved":
            reasons.append(_("The training plan is not approved."))
        elif line.outside_plan:
            reasons.append(_("The plan line was added after the plan was approved."))
        currency = self.his_currency_id
        if self.his_provider_kind == "inhouse" or currency.is_zero(self.his_cost):
            return reasons
        if line:
            tolerance = param(self.env, "training_cost_tolerance", 0.0)
            ceiling = line.estimated_cost * (1 + tolerance / 100.0)
            if currency.compare_amounts(self.his_cost, ceiling) > 0:
                reasons.append(
                    _(
                        "The cost %(cost)s is above the plan line estimate %(estimate)s.",
                        cost=currency.format(self.his_cost),
                        estimate=currency.format(line.estimated_cost),
                    )
                )
        if plan and currency.compare_amounts(self.his_cost + plan._his_committed(self), plan.budget) > 0:
            reasons.append(
                _(
                    "The cost %(cost)s exceeds the remaining yearly budget %(remaining)s.",
                    cost=currency.format(self.his_cost),
                    remaining=currency.format(plan.budget - plan._his_committed(self)),
                )
            )
        return reasons

    def action_his_check(self):
        self._his_check_training_user()
        for event in self.filtered(lambda e: e.his_training_state == "documents"):
            missing = event.his_missing_documents
            if missing:
                raise UserError(_("%(session)s still lacks: %(missing)s.", session=event.name, missing=missing))
            reasons = event._his_exception_list()
            if not reasons:
                event._his_set_state("ready")
                event._his_on_ready()
                continue
            due = fields.Datetime.now() + timedelta(hours=param(self.env, "training_exception_hours", 72))
            event._his_set_state(
                "exception",
                his_exception_due=due,
                his_exception_reminded=False,
                his_exception_escalated=False,
                his_exception_head_by_id=False,
                his_exception_director_by_id=False,
            )
            event.sudo().message_post(body=_("Exception to approve: %s", " ".join(reasons)))
            for role in ("head", "director"):
                user = event._his_company()._his_hr_user(role)
                event._his_task(
                    user,
                    user._his_lang_env()._("Approve the training exception: %s", event.name),
                    due.date(),
                )

    def _his_approver_roles(self):
        user = self.env.user
        roles = []
        if user.has_group("his_hr_dossier.group_hr_head"):
            roles.append("head")
        if user.has_group("his_hr_dossier.group_hr_director"):
            roles.append("director")
        return roles

    def action_his_approve_exception(self):
        roles = self._his_approver_roles()
        if not roles:
            raise AccessError(_("Only the HR Manager and the Executive Director approve a training exception."))
        for event in self.filtered(lambda e: e.his_training_state == "exception").sudo():
            event.write({"his_exception_%s_by_id" % role: self.env.uid for role in roles})
            event.activity_ids.filtered(lambda a: a.user_id == self.env.user).action_feedback()
            if event.his_exception_head_by_id and event.his_exception_director_by_id:
                event.activity_ids.unlink()
                event._his_set_state("ready")
                event._his_on_ready()

    def action_his_refuse(self, reason):
        if not self._his_approver_roles():
            raise AccessError(_("Only the HR Manager and the Executive Director refuse a training exception."))
        if not (reason or "").strip():
            raise UserError(_("Explain why the session is refused."))
        for event in self.filtered(lambda e: e.his_training_state == "exception").sudo():
            event.activity_ids.unlink()
            event._his_set_state("refused", his_refusal_reason=reason, kanban_state="cancel")
            event.registration_ids.filtered(lambda r: r.state != "cancel").action_cancel()
            event.message_post(body=_("Session refused: %s", reason))

    def action_his_open_refuse(self):
        return self.env["his.hr.training.reason"]._his_open(self, "action_his_refuse", _("Refuse the Session"))

    def action_his_cancel(self):
        self._his_check_training_user()
        for event in self.filtered(lambda e: e.his_training_state in BEFORE_DONE).sudo():
            event.activity_ids.unlink()
            event._his_set_state("cancelled", kanban_state="cancel")
            event.registration_ids.filtered(lambda r: r.state != "cancel").action_cancel()
            order = event.his_order_id
            if order and order.state in ("draft", "sent"):
                order.button_cancel()
            elif order and order.state not in ("cancel",):
                order.message_post(body=_("The training session %s was cancelled.", event.name))
            event._his_on_cancel()

    def _his_on_ready(self):
        for event in self:
            event._his_ask_managers(
                event.registration_ids.filtered(lambda r: r.state != "cancel" and not r.his_confirm_state)
            )
            event._his_try_confirm()

    def _his_on_cancel(self):
        self.sudo().his_calendar_event_id.unlink()

    # --- Participants (W2-07 Δ7) ------------------------------------------------------

    def _his_register(self, employee, needs=None, confirmed_by=None):
        self.ensure_one()
        employee = employee.sudo()
        partner = employee.user_id.partner_id or employee.work_contact_id
        vals = {
            "event_id": self.id,
            "partner_id": partner.id,
            "name": employee.name,
            "email": partner.email,
            "his_employee_id": employee.id,
            "his_need_ids": [(6, 0, needs.ids)] if needs else False,
        }
        if confirmed_by:
            vals.update(his_confirm_state="confirmed", his_confirmed_by_id=confirmed_by.id)
        return self.env["event.registration"].sudo().create(vals)

    def action_his_open_register(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Register Participants"),
            "res_model": "his.hr.training.register",
            "view_mode": "form",
            "target": "new",
            "context": {"default_event_id": self.id},
        }

    def action_his_register_needs(self, needs):
        """Inscrit les salaries des besoins (un par salarie, besoins regroupes)."""
        self._his_check_training_user()
        self.ensure_one()
        for employee in needs.employee_id:
            mine = needs.filtered(lambda n, employee=employee: n.employee_id == employee)
            reg = self.registration_ids.filtered(lambda r, e=employee: r.his_employee_id == e and r.state != "cancel")
            if reg:
                reg.sudo().his_need_ids = [(4, n.id) for n in mine]
            else:
                self._his_register(employee, mine)

    def _his_ask_managers(self, registrations):
        """Chaque responsable confirme ou remplace ses participants sous 48 h :
        une tache par responsable et par session."""
        self.ensure_one()
        if not registrations:
            return
        due = fields.Datetime.now() + timedelta(hours=param(self.env, "training_confirm_hours", 48))
        registrations.sudo().write(
            {
                "his_confirm_state": "pending",
                "his_confirm_due": due,
                "his_confirm_reminded": False,
                "his_confirm_escalated": False,
            }
        )
        activity_type = self.env.ref("his_hr_training.mail_activity_training_confirm")
        by_user = {}
        for reg in registrations.sudo():
            by_user.setdefault(reg._his_answerer(), reg)
        for user, reg in by_user.items():
            open_task = self.sudo().registration_ids.activity_ids.filtered(
                lambda a, user=user: a.user_id == user and a.activity_type_id == activity_type
            )
            if open_task:
                continue
            reg.activity_schedule(
                "his_hr_training.mail_activity_training_confirm",
                summary=user._his_lang_env()._(
                    "Confirm or replace your team's participants: %(session)s", session=self.name
                ),
                user_id=user.id,
                date_deadline=due.date(),
            )

    def _his_participants_confirmed(self):
        self.ensure_one()
        active = self.registration_ids.filtered(lambda r: r.state != "cancel")
        return bool(active) and all(r.his_confirm_state == "confirmed" for r in active)

    # --- Invitations (W2-07 Δ8) ---------------------------------------------------------

    def _his_on_confirmed(self):
        for event in self.sudo():
            event._his_own_survey()
            event._his_invite(event.registration_ids.filtered(lambda r: r.state != "cancel"))

    def _his_own_survey(self):
        """Une copie du questionnaire par session : les reponses par QR code
        (feuille de presence) restent attribuables a cette session."""
        template = self.env.ref("his_hr_training.survey_training_evaluation", raise_if_not_found=False)
        for event in self.sudo():
            source = event.his_evaluation_survey_id or template
            if source and (source == template or source.his_training_event_ids - event):
                # Lu par la formation (restriction) et la Responsable RH (gestionnaire Sondages), pas
                # par les autres officiers Sondages (spec 6.3).
                readers = self.env.ref("his_hr_dossier.group_hr_training").sudo().all_user_ids.filtered("active")
                event.his_evaluation_survey_id = source.copy(
                    {"title": _("Evaluation: %s", event.name), "restrict_user_ids": [(6, 0, readers.ids)]}
                )

    def _his_invite(self, registrations):
        """Une invitation d'agenda par session ; l'accepter vaut accuse de reception."""
        self.ensure_one()
        partners = registrations.sudo().partner_id
        if not partners:
            return
        meeting = self.his_calendar_event_id
        if not meeting:
            organiser = self._his_company()._his_hr_user("training")
            self.sudo().write(
                {
                    "his_calendar_event_id": self.env["calendar.event"]
                    .sudo()
                    .create(
                        {
                            "name": self.name,
                            "start": self.date_begin,
                            "stop": self.date_end,
                            "location": self.his_room_id.name or False,
                            "user_id": organiser.id,
                            "partner_ids": [(6, 0, partners.ids)],
                            "description": organiser._his_lang_env()._(
                                "Training session. Accepting this invitation confirms you received it."
                            ),
                        }
                    )
                    .id,
                    "his_invited_on": fields.Datetime.now(),
                }
            )
        elif partners - meeting.partner_ids:
            meeting.sudo().partner_ids = [(4, p.id) for p in partners - meeting.partner_ids]

    # --- Bon de commande (W2-07 Δ5) ---------------------------------------------------

    def action_his_request_order(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Request Purchase Order"),
            "res_model": "his.hr.training.order",
            "view_mode": "form",
            "target": "new",
            "context": {"default_event_id": self.id},
        }

    def _his_order_ok(self):
        self.ensure_one()
        if self.his_provider_kind == "inhouse" or self.his_currency_id.is_zero(self.his_cost):
            return True
        return self.his_order_id.state in ("purchase", "done")

    def _his_try_confirm(self):
        """Pret → confirme : commande confirmee (ou sans cout), salle,
        participants confirmes. Puis les invitations partent."""
        for event in self.sudo().filtered(lambda e: e.his_training_state == "ready"):
            if event._his_order_ok() and event.his_room_id and event._his_participants_confirmed():
                event._his_set_state("confirmed")
                event._his_on_confirmed()

    # --- Echeances ---------------------------------------------------------------

    @api.model
    def _his_cron_sessions(self, now):
        Event = self.sudo()
        for event in Event.search([("his_training_state", "=", "exception"), ("his_exception_due", "<=", now)]):
            company = event._his_company()
            if not event.his_exception_reminded:
                if not event.his_exception_head_by_id:
                    user = company._his_hr_user("head")
                    event._his_task(
                        user, user._his_lang_env()._("Reminder: approve the training exception: %s", event.name)
                    )
                if not event.his_exception_director_by_id:
                    user = company._his_hr_user("director")
                    event._his_task(
                        user, user._his_lang_env()._("Reminder: approve the training exception: %s", event.name)
                    )
                event.his_exception_reminded = True
            elif not event.his_exception_escalated and event.his_exception_due + timedelta(hours=24) <= now:
                user = company._his_hr_user("director")
                event._his_task(user, user._his_lang_env()._("Overdue: training exception for %s", event.name))
                event.his_exception_escalated = True
        for event in Event.search(
            [("his_training_state", "=", "ready"), ("his_order_due", "<=", now), ("his_order_id", "!=", False)]
        ):
            order = event.his_order_id
            if order.state in ("purchase", "done", "cancel") or not order.his_sent_to_finance_on:
                # Confirmee, annulee, ou renvoyee a la RH : rien n'attend la Finance.
                continue
            if not event.his_order_reminded:
                order.sudo().message_post(
                    body=_(
                        "The training session %(session)s needed this order by %(due)s.",
                        session=event.name,
                        due=fields.Datetime.to_string(event.his_order_due),
                    ),
                )
                event.his_order_reminded = True
            elif not event.his_order_escalated and event.his_order_due + timedelta(hours=24) <= now:
                head = event._his_company()._his_hr_user("head")
                event._his_task(head, head._his_lang_env()._("Training order late at Finance: %s", order.name))
                event.his_order_escalated = True
        Event._his_cron_confirmations(now)
        Event.search([("his_training_state", "=", "ready")])._his_try_confirm()
        Event._his_cron_invitations(now)
        Event._his_cron_evaluations(now)

    @api.model
    def _his_cron_confirmations(self, now):
        Reg = self.env["event.registration"].sudo()
        pending = Reg.search(
            [
                ("his_confirm_state", "=", "pending"),
                ("his_confirm_due", "<=", now),
                ("state", "!=", "cancel"),
                ("event_id.his_training_state", "in", ("ready", "confirmed")),
            ]
        )
        for event in pending.event_id:
            regs = pending.filtered(lambda r, event=event: r.event_id == event)
            company = event._his_company()
            to_remind = regs.filtered(lambda r: not r.his_confirm_reminded)
            reminded_users = set()
            for reg in to_remind:
                user = reg._his_answerer()
                if user.id not in reminded_users:
                    reg.activity_schedule(
                        "his_hr_training.mail_activity_training_confirm",
                        summary=user._his_lang_env()._(
                            "Reminder: confirm or replace your team's participants: %s", event.name
                        ),
                        user_id=user.id,
                    )
                    reminded_users.add(user.id)
            to_remind.his_confirm_reminded = True
            late = regs.filtered(
                lambda r: (
                    r.his_confirm_reminded
                    and not r.his_confirm_escalated
                    and r.his_confirm_due + timedelta(hours=24) <= now
                )
            )
            if late:
                user = company._his_hr_user("training")
                event._his_task(
                    user,
                    user._his_lang_env()._(
                        "Participants still unconfirmed for %(session)s: %(names)s",
                        session=event.name,
                        names=", ".join(late.mapped("name")),
                    ),
                )
                late.his_confirm_escalated = True

    @api.model
    def _his_cron_invitations(self, now):
        hours = param(self.env, "training_ack_hours", 48)
        for event in self.sudo().search([("his_training_state", "=", "confirmed"), ("his_invited_on", "!=", False)]):
            active = event.registration_ids.filtered(lambda r: r.state != "cancel")
            if event.his_invited_on + timedelta(hours=hours) <= now:
                silent = active.filtered(lambda r: not r.his_ack_reminded and r.his_ack == "needsAction")
                for reg in silent:
                    reg._his_notify(
                        reg._his_lang_env()._(
                            "Please accept the invitation to %s: it confirms you received it.", event.name
                        )
                    )
                silent.his_ack_reminded = True
            day = event.date_begin.date()
            if not event.his_j1_sent and day - timedelta(days=1) <= now.date() < day:
                for reg in active:
                    reg._his_notify(
                        reg._his_lang_env()._(
                            "Reminder: %(session)s starts tomorrow at %(room)s.",
                            session=event.name,
                            room=event.his_room_id.name or "",
                        )
                    )
                event.his_j1_sent = True

    # --- Presence, evaluation, rapport, cloture (W2-07 Δ9-11) -------------------------

    def action_his_mark_done(self):
        self._his_check_training_user()
        for event in self.sudo().filtered(lambda e: e.his_training_state == "confirmed"):
            event._his_set_state("done")
            event.registration_ids._his_close_confirm_tasks(force=True)
            absent = event.registration_ids.filtered(lambda r: r.state not in ("done", "cancel"))
            absent.write({"his_no_show": True})
            for reg in absent:
                if reg._his_on_leave():
                    continue
                manager = reg._his_manager_user()
                if manager:
                    reg.message_notify(
                        partner_ids=manager.partner_id.ids,
                        subject=event.name,
                        body=manager._his_lang_env()._(
                            "%(name)s did not attend %(session)s and had no approved leave that day.",
                            name=reg.name,
                            session=event.name,
                        ),
                    )

    @api.model
    def _his_cron_evaluations(self, now):
        days = param(self.env, "training_evaluation_days", 1)
        for event in self.sudo().search(
            [("his_training_state", "in", ("done", "closed")), ("his_evaluations_sent", "=", False)]
        ):
            if event.date_end.date() + timedelta(days=days) <= now.date():
                event._his_safely(event._his_send_evaluations)
        report_days = param(self.env, "training_report_days", 2)
        for event in self.sudo().search(
            [
                ("his_training_state", "in", ("done", "closed")),
                ("his_evaluations_sent", "=", True),
                ("his_report_file_name", "=", False),
            ]
        ):
            answers = event.registration_ids.his_evaluation_input_id
            all_done = bool(answers) and all(a.state == "done" for a in answers)
            if all_done or event.date_end.date() + timedelta(days=report_days) <= now.date():
                event._his_safely(event._his_make_report)

    def _his_safely(self, step):
        """Une session en echec (PDF, courriel) est journalisee et reessayee a
        l'heure suivante, sans bloquer les autres echeances."""
        try:
            with self.env.cr.savepoint():
                step()
        except Exception:  # pylint: disable=broad-exception-caught
            # Toute panne d'une session (PDF, SMTP...) : journaliser, ne pas bloquer les autres.
            _logger.exception("Training step %s failed for %s", step.__name__, self.display_name)

    def _his_survey_url(self):
        self.ensure_one()
        survey = self.sudo().his_evaluation_survey_id
        return survey.get_base_url() + survey.get_start_url() if survey else ""

    def _his_survey_qr_src(self):
        """Le QR code de la feuille de presence : le questionnaire de la session."""
        return "/report/barcode/?barcode_type=QR&value=%s&width=150&height=150" % quote_plus(self._his_survey_url())

    def _his_send_evaluations(self):
        for event in self.sudo():
            event._his_own_survey()
            survey = event.his_evaluation_survey_id
            for reg in event.registration_ids.filtered(lambda r: r.state == "done" and not r.his_evaluation_input_id):
                user = reg.his_employee_id.user_id
                answer = survey._create_answer(
                    user=user if user else False,
                    partner=reg.partner_id if not user else False,
                    check_attempts=False,
                    lang_id=his_lang_id(self.env, user.lang, reg.partner_id.lang),
                )
                reg.his_evaluation_input_id = answer
                link = answer.get_base_url() + answer.get_start_url()
                lang_env = reg._his_lang_env()
                reg._his_notify(
                    Markup("<p>%s</p><p><a href='%s'>%s</a></p>")
                    % (
                        lang_env._("How was %s? Two minutes of your time help us improve.", event.name),
                        link,
                        lang_env._("Answer"),
                    )
                )
            event.his_evaluations_sent = True

    def _his_report_data(self):
        self.ensure_one()
        regs = self.sudo().registration_ids.filtered(lambda r: r.state != "cancel")
        attended = regs.filtered(lambda r: r.state == "done")
        survey = self.sudo().his_evaluation_survey_id
        answers = self.env["survey.user_input"].sudo().search([("survey_id", "=", survey.id), ("state", "=", "done")])
        questions = []
        for question in survey.question_ids.filtered(lambda q: q.question_type == "simple_choice"):
            lines = answers.user_input_line_ids.filtered(
                lambda line, q=question: line.question_id == q and not line.skipped
            )
            # None, pas zero : personne n'a repondu (le rapport l'ecrit en toutes lettres).
            questions.append((question.title, sum(lines.mapped("answer_score")) / len(lines) if lines else None))
        comments = [
            line.value_text_box
            for line in answers.user_input_line_ids
            if line.question_id.question_type == "text_box" and line.value_text_box
        ]
        return {
            "attendance_rate": round(100.0 * len(attended) / len(regs), 2) if regs else None,
            "response_rate": round(100.0 * len(answers) / len(attended), 2) if attended else None,
            "questions": questions,
            "score": round(sum(answers.mapped("scoring_percentage")) / len(answers), 2) if answers else None,
            "comments": comments,
        }

    def _his_make_report(self):
        Report = self.env["ir.actions.report"].sudo()
        for event in self.sudo():
            pdf = Report._render_qweb_pdf("his_hr_training.report_training_evaluation", event.ids)[0]
            event.write(
                {
                    "his_report_file": base64.b64encode(pdf),
                    "his_report_file_name": _("Training report - %s.pdf", event.name),
                }
            )
            company = event._his_company()
            head = company._his_hr_user("head")
            event._his_task(head, head._his_lang_env()._("Review the training report: %s", event.name))
            director = company._his_hr_user("director")
            event.message_notify(
                partner_ids=director.partner_id.ids,
                subject=event.name,
                body=director._his_lang_env()._("The training report of %s is available.", event.name),
            )

    def action_his_close(self):
        self._his_check_training_user()
        for event in self.sudo():
            if event.his_training_state != "done":
                raise UserError(_("%s is not done yet.", event.name))
            if not event.his_report_file_name:
                raise UserError(_("The training report of %s is not generated yet.", event.name))
            attended = event.registration_ids.filtered(lambda r: r.state == "done")
            missing = attended.filtered(lambda r: not r.his_certificate_doc_id and not r.his_no_certificate)
            if missing:
                raise UserError(
                    _("Attach the certificate, or tick “No Certificate”, for: %s.", ", ".join(missing.mapped("name")))
                )
            order = event.his_order_id
            if order and order._his_awaits_service():
                period = "%s - %s" % (
                    fields.Date.to_string(event.date_begin.date()),
                    fields.Date.to_string(event.date_end.date()),
                )
                order.with_user(self.env.user)._his_certify_service(
                    period, _("Training session %s closed.", event.name)
                )
            if order and order.state in ("purchase", "done") and order._his_awaits_service():
                raise UserError(_("Confirm the service done on %s before closing.", order.name))
            amount = order._his_amount_company() if order and order.state in ("purchase", "done") else 0.0
            share = amount / len(attended) if attended else 0.0
            attended.write({"his_cost_share": share})
            event._his_set_state("closed")
