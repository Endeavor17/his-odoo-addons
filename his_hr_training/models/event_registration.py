from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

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
        if vals.get("his_certificate_file"):
            self.filtered(lambda r: r.event_id.his_is_training and r.his_employee_id)._his_file_certificate()
        return res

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

    def _his_close_manager_task(self):
        """Plus rien a confirmer pour cette responsable sur cette session : sa tache se ferme."""
        for reg in self.sudo():
            manager = reg._his_manager_user()
            event = reg.event_id
            still = event.registration_ids.filtered(
                lambda r, manager=manager: (
                    r.state != "cancel" and r.his_confirm_state == "pending" and r._his_manager_user() == manager
                )
            )
            if not still:
                event.registration_ids.activity_ids.filtered(
                    lambda a, manager=manager: (
                        a.user_id == (manager or a.user_id)
                        and a.summary
                        and a.summary.startswith(manager._his_lang_env()._("Confirm or replace"))
                    )
                ).action_feedback()

    def action_his_confirm(self):
        self._his_check_may_answer()
        for reg in self.sudo().filtered(lambda r: r.state != "cancel"):
            reg.write({"his_confirm_state": "confirmed", "his_confirmed_by_id": self.env.uid})
        self._his_close_manager_task()
        self.sudo().event_id._his_try_confirm()

    def action_his_replace(self, employee):
        self.ensure_one()
        hr = self._his_check_may_answer()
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
        old._his_close_manager_task()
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
        res = super().write(vals)
        if vals.get("state") == "declined":
            self._his_training_declined()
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
            user = reg._his_manager_user() or event._his_company()._his_hr_user("training")
            reg.message_post(body=_("%s declined the invitation.", reg.name))
            reg.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=user._his_lang_env()._(
                    "%(name)s declined %(session)s: replace them or confirm their presence",
                    name=reg.name,
                    session=event.name,
                ),
                user_id=user.id,
            )
