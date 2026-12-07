from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import html2plaintext

ACK_STATES = [
    ("needsAction", "No Answer"),
    ("tentative", "Tentative"),
    ("declined", "Declined"),
    ("accepted", "Acknowledged"),
]


class EventRegistration(models.Model):
    """Participant d'une session de formation : sa responsable confirme ou le
    remplace (W2-07 Δ7), l'invitation acceptee vaut accuse de reception (Δ8)."""

    _inherit = "event.registration"

    his_need_ids = fields.Many2many("his.hr.training.need", string="Training Needs")
    his_confirm_state = fields.Selection(
        [("pending", "To Confirm"), ("confirmed", "Confirmed")],
        string="Manager Confirmation",
        readonly=True,
        copy=False,
    )
    his_confirm_due = fields.Datetime(string="Confirm By", readonly=True, copy=False)
    his_confirm_reminded = fields.Boolean(readonly=True, copy=False)
    his_confirm_escalated = fields.Boolean(readonly=True, copy=False)
    his_confirmed_by_id = fields.Many2one("res.users", string="Confirmed By", readonly=True, copy=False)
    his_ack = fields.Selection(ACK_STATES, string="Invitation", compute="_compute_his_ack")
    his_ack_reminded = fields.Boolean(readonly=True, copy=False)
    his_no_show = fields.Boolean(string="No-show", readonly=True, copy=False)
    his_evaluation_input_id = fields.Many2one("survey.user_input", string="Evaluation", readonly=True, copy=False)
    his_certificate_file = fields.Binary(string="Certificate", attachment=True, copy=False)
    his_certificate_name = fields.Char(string="Certificate File Name", copy=False)
    his_certificate_doc_id = fields.Many2one(
        "his.hr.document", string="Certificate Document", readonly=True, copy=False
    )
    his_no_certificate = fields.Boolean(string="No Certificate", copy=False)
    his_currency_id = fields.Many2one(related="event_id.his_currency_id")
    his_cost_share = fields.Monetary(
        string="Training Cost Share", currency_field="his_currency_id", readonly=True, copy=False
    )
    # La fiche du participant montre la session : salle, formateur, programme.
    his_room_id = fields.Many2one(related="event_id.his_room_id")
    his_trainer_id = fields.Many2one(related="event_id.his_trainer_id")
    his_programme = fields.Html(string="Programme", compute="_compute_his_programme", compute_sudo=True)

    @api.depends("event_id.description")
    def _compute_his_programme(self):
        # Les sessions creees avant ce module portent le texte de demonstration des
        # evenements : ce n'est pas un programme, on ne l'affiche pas.
        demo = html2plaintext(self.env["event.event"]._default_description() or "").strip()
        for reg in self:
            text = reg.event_id.description
            reg.his_programme = False if not text or html2plaintext(text).strip() == demo else text

    @api.depends_context("his_training_title")
    def _compute_display_name(self):
        # Dans « Formations de l'equipe », le fil d'Ariane nomme la session, pas la personne.
        if not self.env.context.get("his_training_title"):
            return super()._compute_display_name()
        for reg in self:
            reg.display_name = "%s · %s" % (reg.event_id.name or "", reg.name or "")

    def _compute_his_ack(self):
        for reg in self:
            meeting = reg.event_id.sudo().his_calendar_event_id
            attendee = meeting.attendee_ids.filtered(lambda a, reg=reg: a.partner_id == reg.partner_id)[:1]
            reg.his_ack = attendee.state if attendee else False

    @api.model_create_multi
    def create(self, vals_list):
        regs = super().create(vals_list)
        training = regs.filtered(lambda r: r.event_id.his_is_training and r.his_employee_id)
        for event in training.event_id:
            mine = training.filtered(lambda r, event=event: r.event_id == event)
            if event.his_training_state in ("ready", "confirmed"):
                event._his_ask_managers(mine.filtered(lambda r: not r.his_confirm_state))
            if event.his_training_state == "confirmed" and event.his_calendar_event_id:
                event._his_invite(mine)
        return regs

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") == "cancel":
            self._his_leave_invitation()
        if vals.get("his_certificate_file"):
            self.filtered(lambda r: r.event_id.his_is_training and r.his_employee_id)._his_file_certificate()
        return res

    def _his_leave_invitation(self):
        """Un participant annule ou remplace quitte l'invitation d'agenda."""
        for reg in self.sudo().filtered(lambda r: r.event_id.his_is_training and r.event_id.his_calendar_event_id):
            meeting = reg.event_id.his_calendar_event_id
            others = reg.event_id.registration_ids.filtered(
                lambda r, reg=reg: r != reg and r.state != "cancel" and r.partner_id == reg.partner_id
            )
            if reg.partner_id in meeting.partner_ids and not others:
                meeting.partner_ids = [(3, reg.partner_id.id)]

    def _his_on_attended(self):
        res = super()._his_on_attended()
        for reg in self.sudo().filtered(lambda r: r.event_id.his_is_training):
            reg.his_need_ids.filtered(lambda n: n.state in ("open", "planned")).write({"state": "done"})
        return res

    def _his_file_certificate(self):
        """L'attestation entre au dossier du salarie (Adm. 21) et a son parcours (Adm. 22)."""
        doc_type = self.env.ref("his_hr_training.doc_type_training_certificate")
        Document = self.env["his.hr.document"].sudo()
        for reg in self.sudo():
            vals = {
                "file": reg.his_certificate_file,
                "file_name": reg.his_certificate_name or "%s.pdf" % reg.event_id.name,
            }
            if reg.his_certificate_doc_id:
                reg.his_certificate_doc_id.write(vals)
            else:
                reg.his_certificate_doc_id = Document.create(
                    dict(
                        vals,
                        employee_id=reg.his_employee_id.id,
                        type_id=doc_type.id,
                        state="accepted",
                        checked_by_id=self.env.uid,
                        checked_on=fields.Date.context_today(self),
                    )
                )
            self.env["hr.resume.line"].sudo().search(
                [("employee_id", "=", reg.his_employee_id.id), ("event_id", "=", reg.event_id.id)]
            ).his_certificate_doc_id = reg.his_certificate_doc_id

    # --- Responsable ---------------------------------------------------------------

    def _his_manager_user(self):
        self.ensure_one()
        return self.sudo().his_employee_id.parent_id.user_id.filtered("active")

    def _his_answerer(self):
        """Qui confirme ce participant : sa responsable, sinon la formation RH."""
        self.ensure_one()
        return self._his_manager_user() or self.sudo().event_id._his_company()._his_hr_user("training")

    def _his_lang_env(self):
        """L'environnement dans la langue du participant (messages qu'il recoit)."""
        self.ensure_one()
        reg = self.sudo()
        lang = reg.his_employee_id.user_id.lang or reg.partner_id.lang or self.env.lang
        return self.with_context(lang=lang).env

    def _his_check_may_answer(self):
        hr = (
            self.env.su
            or self.env.user.has_group("his_hr_dossier.group_hr_training")
            or self.env.user.has_group("his_hr_dossier.group_hr_head")
        )
        for reg in self:
            if not hr and reg._his_manager_user() != self.env.user:
                raise AccessError(_("Only the participant's manager or HR Training answers for %s.", reg.name))
        return hr

    def _his_close_confirm_tasks(self, force=False):
        """Plus rien a confirmer pour cette personne sur cette session (ou la
        session est passee) : ses taches de confirmation et relances se ferment."""
        activity_type = self.env.ref("his_hr_training.mail_activity_training_confirm")
        for reg in self.sudo():
            user = reg._his_answerer()
            event = reg.event_id
            still = event.registration_ids.filtered(
                lambda r, user=user: (
                    r.state not in ("cancel", "done") and r.his_confirm_state == "pending" and r._his_answerer() == user
                )
            )
            if force or not still:
                event.registration_ids.activity_ids.filtered(
                    lambda a, user=user: a.user_id == user and a.activity_type_id == activity_type
                ).action_feedback()

    def _his_check_answerable(self):
        for reg in self.sudo():
            if reg.event_id.his_training_state not in ("ready", "confirmed") or reg.state in ("done", "cancel"):
                raise UserError(_("%s can no longer be confirmed or replaced.", reg.name))

    def action_his_confirm(self):
        self._his_check_may_answer()
        self._his_check_answerable()
        for reg in self.sudo():
            reg.write({"his_confirm_state": "confirmed", "his_confirmed_by_id": self.env.uid})
        self._his_close_confirm_tasks()
        self.sudo().event_id._his_try_confirm()

    def action_his_replace(self, employee):
        self.ensure_one()
        hr = self._his_check_may_answer()
        self._his_check_answerable()
        old = self.sudo()
        if not hr and employee.sudo().parent_id != old.his_employee_id.parent_id:
            raise AccessError(_("Replace %s with someone of your own team.", old.name))
        event = old.event_id
        if event.registration_ids.filtered(lambda r: r.his_employee_id == employee and r.state != "cancel"):
            raise UserError(
                _("%(employee)s is already registered to %(session)s.", employee=employee.name, session=event.name)
            )
        old.action_cancel()
        new = event._his_register(employee, confirmed_by=self.env.user)
        old.message_post(
            body=_("Replaced by %(employee)s (%(user)s).", employee=employee.name, user=self.env.user.name)
        )
        old._his_close_confirm_tasks()
        event._his_try_confirm()
        return new

    def action_his_open_replace(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Replace Participant"),
            "res_model": "his.hr.training.replace",
            "view_mode": "form",
            "target": "new",
            "context": {"default_registration_id": self.id},
        }

    def _his_on_leave(self):
        """Une absence approuvee couvre-t-elle la session ?"""
        self.ensure_one()
        event = self.event_id
        return bool(
            self.env["hr.leave"]
            .sudo()
            .search_count(
                [
                    ("employee_id", "=", self.his_employee_id.id),
                    ("state", "=", "validate"),
                    ("date_from", "<", event.date_end),
                    ("date_to", ">", event.date_begin),
                ],
                limit=1,
            )
        )

    def get_formview_id(self, access_uid=None):
        """La responsable (sans droits Evenements) ouvre la fiche RH du participant."""
        user = self.env["res.users"].browse(access_uid) if access_uid else self.env.user
        if self.event_id.sudo().his_is_training and not user.has_group("event.group_event_registration_desk"):
            return self.env.ref("his_hr_training.event_registration_view_form_his_team").id
        return super().get_formview_id(access_uid=access_uid)

    def _his_notify(self, body):
        for reg in self.sudo():
            if reg.partner_id:
                reg.message_notify(
                    partner_ids=reg.partner_id.ids,
                    body=body,
                    subject=reg.event_id.name,
                )


class CalendarAttendee(models.Model):
    _inherit = "calendar.attendee"

    def write(self, vals):
        newly = self.filtered(lambda a: a.state != "declined") if vals.get("state") == "declined" else self.browse()
        res = super().write(vals)
        newly._his_training_declined()
        return res

    def _his_training_declined(self):
        """Un refus ne retire personne (« aucune annulation possible ») : la
        responsable remplace ou confirme la presence."""
        Event = self.env["event.event"].sudo()
        for attendee in self.sudo():
            event = Event.search(
                [("his_calendar_event_id", "=", attendee.event_id.id), ("his_is_training", "=", True)], limit=1
            )
            reg = event.registration_ids.filtered(
                lambda r, attendee=attendee: r.partner_id == attendee.partner_id and r.state != "cancel"
            )[:1]
            if not reg:
                continue
            user = reg._his_answerer()
            training = event._his_company()._his_hr_user("training")
            reg.message_post(body=_("%s declined the invitation.", reg.name))
            if training != user:
                reg.message_notify(
                    partner_ids=training.partner_id.ids,
                    subject=event.name,
                    body=training._his_lang_env()._(
                        "%(name)s declined %(session)s.", name=reg.name, session=event.name
                    ),
                )
            reg.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=user._his_lang_env()._(
                    "%(name)s declined %(session)s: replace them or confirm their presence",
                    name=reg.name,
                    session=event.name,
                ),
                user_id=user.id,
            )
