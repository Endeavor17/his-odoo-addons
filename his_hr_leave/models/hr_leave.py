import base64
import logging
import math
from datetime import datetime, time, timedelta

import pytz
from odoo import Command, _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date, formatLang

_logger = logging.getLogger(__name__)

# Ce qui vaut decision sur un conge ; annuler le sien reste permis.
DECISIONS = ("confirm", "validate1", "validate", "refuse")
# Ce que la direction peut decider, par etat (elle valide en une fois).
DIRECTOR_STEPS = {
    "confirm": ("validate", "refuse"),
    "validate1": ("validate", "refuse"),
    "validate": ("refuse",),
    "refuse": ("validate",),
}
# Ce qui change un conge deja approuve.
TERMS = {
    "employee_id",
    "holiday_status_id",
    "date_from",
    "date_to",
    "request_date_from",
    "request_date_to",
    "request_date_from_period",
    "request_date_to_period",
    "request_hour_from",
    "request_hour_to",
    "request_unit_half",
    "request_unit_hours",
    "number_of_days",
    "number_of_hours",
}


class HrLeave(models.Model):
    _inherit = "hr.leave"

    his_certificate_document_id = fields.Many2one(
        "his.hr.document", string="Leave Certificate", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    his_reminded = fields.Boolean(readonly=True, copy=False)
    his_escalated = fields.Boolean(readonly=True, copy=False)
    his_late = fields.Boolean(
        string="Declared Late", readonly=True, copy=False, help="Declared after the transmission delay (Adm. 23)."
    )
    his_certificate = fields.Boolean(related="holiday_status_id.his_certificate")
    # Refonte RH etape 2 (Registre) : ce que le formulaire dit avant les dates.
    his_leave_type_name = fields.Char(related="holiday_status_id.name", string="Leave Type Name")
    his_balance_after = fields.Float(string="Balance After", compute="_compute_his_registre")
    his_duration_label = fields.Char(string="Duration", compute="_compute_his_registre")
    his_next_step = fields.Char(string="Next Step", compute="_compute_his_registre")
    his_refuse_reason = fields.Char(string="Refusal Reason", readonly=True, copy=False)

    @api.model
    def _his_param(self, key, default):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default) or default)

    # --- Jours calendaires (Loi 90-11 art. 41) --------------------------------

    def _get_durations(self, check_leave_type=True, resource_calendar=None):
        result = super()._get_durations(check_leave_type=check_leave_type, resource_calendar=resource_calendar)
        for leave in self:
            leave_type = leave.holiday_status_id
            if (
                not leave_type.his_calendar_days
                or leave_type.request_unit == "hour"
                or leave.request_unit_hours
                or not (leave.request_date_from and leave.request_date_to)
            ):
                continue
            first, last = leave.request_date_from, leave.request_date_to
            days = {first + timedelta(days=i) for i in range((last - first).days + 1)}
            if not leave_type.include_public_holidays_in_duration:
                days -= leave._his_public_holidays(first, last)
            count = len(days)
            # Demi-journees comme le natif : debut l'apres-midi, fin le matin.
            if leave.request_unit_half:
                count -= 0.5 * (leave.request_date_from_period == "pm") + 0.5 * (leave.request_date_to_period == "am")
            result[leave.id] = (max(0, count), result.get(leave.id, (0, 0))[1])
        return result

    def _his_public_holidays(self, first, last):
        """Les jours feries de la societe entre deux dates. Un jour est ferie
        si le ferie couvre son midi local : robuste au decalage UTC."""
        self.ensure_one()
        tz = pytz.timezone(self.employee_id.tz or self.env.user.tz or "Africa/Algiers")
        holidays = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("resource_id", "=", False),
                    ("company_id", "in", [False, self.company_id.id or self.env.company.id]),
                    ("date_from", "<=", datetime.combine(last + timedelta(days=1), time.min)),
                    ("date_to", ">=", datetime.combine(first - timedelta(days=1), time.min)),
                ]
            )
        )
        found = set()
        day = first
        while day <= last:
            noon = tz.localize(datetime.combine(day, time(12))).astimezone(pytz.utc).replace(tzinfo=None)
            if any(h.date_from <= noon <= h.date_to for h in holidays):
                found.add(day)
            day += timedelta(days=1)
        return found

    # --- Declaration d'un arret (W2-03) ----------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        if not self.env.su:
            # Sur le resultat : l'etat peut aussi venir d'un default_state du contexte.
            leaves.filtered(
                lambda lv: lv.state != "confirm" and lv.validation_type != "no_validation"
            )._his_check_decider()
        leaves.filtered(lambda lv: lv.holiday_status_id.his_certificate and lv.employee_id)._his_on_declared()
        return leaves

    def write(self, vals):
        was_certificate = {lv.id: lv.holiday_status_id.his_certificate for lv in self}
        # Allonger un conge approuve, ou le passer a son nom, c'est l'approuver : verifie avant et apres.
        decided = not self.env.su and bool({"state", *TERMS} & vals.keys())
        if decided:
            if TERMS & vals.keys():
                self._his_approved()._his_check_decider()
            if vals.get("state") and self.env.context.get("leave_fast_create"):
                # Le coeur saute alors son controle, et un appel RPC peut poser cette cle.
                self._check_approval_update(vals["state"])
        res = super().write(vals)
        if decided:
            self._his_approved()._his_check_decider()
        if vals.get("state") in ("refuse", "cancel"):
            self._his_cancel_deadlines()
        if "holiday_status_id" in vals:
            # Un conge bascule en arret apres coup : parcours d'un arret, piece comprise.
            became = self.filtered(
                lambda lv: lv.holiday_status_id.his_certificate and lv.employee_id and not was_certificate[lv.id]
            )
            became._his_on_declared()
            (self - became)._his_move_certificates()
        return res

    def _message_post_after_hook(self, message, msg_vals):
        res = super()._message_post_after_hook(message, msg_vals)
        # Chatter ou courriel : la piece part au dossier et quitte le message,
        # sinon la responsable la lirait (et la recevrait) avec le fil.
        if self.holiday_status_id.his_certificate and message.attachment_ids:
            self._his_move_certificates()
            message.sudo().attachment_ids = [Command.clear()]
            if self.sudo().message_main_attachment_id:
                self.sudo().message_main_attachment_id = False
        return res

    def _his_on_declared(self):
        hours = self._his_param("sick_transmission_hours", 48)
        accident_hours = self._his_param("work_accident_hours", 48)
        now = fields.Datetime.now()
        for leave in self.sudo():
            company = leave.employee_id.company_id or self.env.company
            admin = company._his_hr_user("admin")
            if leave.date_from and now - leave.date_from > timedelta(hours=hours):
                leave.his_late = True
            leave_type = leave.holiday_status_id
            for plan in leave_type.his_conformity_plan_id | leave_type.his_procedure_plan_id:
                for step in plan.template_ids:
                    leave.activity_schedule(
                        activity_type_id=step.activity_type_id.id or self.env.ref("mail.mail_activity_data_todo").id,
                        summary=step.summary,
                        note=step.note,
                        user_id=admin.id,
                    )
            manager = leave.employee_id.parent_id.user_id
            if manager:
                # Type et dates seulement : jamais la piece ni le diagnostic.
                lang = manager._his_lang_env()
                leave.message_notify(
                    partner_ids=manager.partner_id.ids,
                    subject=lang._("Absence of %s", leave.employee_id.name),
                    body=lang._(
                        "%(name)s is absent (%(type)s) from %(start)s to %(end)s.",
                        name=leave.employee_id.name,
                        type=leave_type.with_env(lang).name,
                        start=format_date(lang, leave.request_date_from),
                        end=format_date(lang, leave.request_date_to),
                    ),
                )
            if leave_type == self.env.ref("his_hr_leave.leave_type_work_accident"):
                days = math.ceil(accident_hours / 24)
                self.env["his.hr.deadline"]._his_sync(
                    leave,
                    "work_accident",
                    fields.Date.context_today(self) + timedelta(days=days),
                    leave.employee_id,
                    owner=admin,
                    alert_days=days,
                    reminder_days=1,
                    escalation_days=0,
                )
        self._his_move_certificates()

    def _his_move_certificates(self):
        """Les pieces d'un arret quittent le conge pour le dossier du salarie :
        la responsable lit le conge, jamais le certificat (Sensible, medical)."""
        cert_type = self.env.ref("his_hr_leave.doc_type_absence_certificate")
        Attachment = self.env["ir.attachment"].sudo()
        Doc = self.env["his.hr.document"].sudo()
        for leave in self.sudo().filtered(lambda lv: lv.holiday_status_id.his_certificate and lv.employee_id):
            attachments = Attachment.search([("res_model", "=", "hr.leave"), ("res_id", "=", leave.id)])
            if not attachments:
                continue
            doc = Doc.search([("leave_id", "=", leave.id), ("type_id", "=", cert_type.id)], limit=1) or Doc.create(
                {"employee_id": leave.employee_id.id, "type_id": cert_type.id, "leave_id": leave.id}
            )
            if not doc.file:
                first = attachments[0]
                doc.write({"file": first.datas, "file_name": first.name, "state": "uploaded"})
            attachments.write({"res_model": "his.hr.document", "res_id": doc.id})

    def action_his_open_certificate(self):
        self.ensure_one()
        doc = self.env["his.hr.document"].search([("leave_id", "=", self.id)], limit=1)
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.document",
            "res_id": doc.id,
            "view_mode": "form",
        }

    def action_his_work_accident_filed(self):
        if not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration files the work accident declaration."))
        deadlines = (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("res_model", "=", "hr.leave"), ("res_id", "in", self.ids), ("kind", "=", "work_accident")])
        )
        deadlines.filtered(lambda d: d.state not in ("done", "cancelled")).action_done()
        for leave in self.sudo():
            leave.message_post(body=_("Work accident declaration filed with the CNAS."))

    def _his_cancel_deadlines(self):
        for leave in self.sudo():
            for kind in ("work_accident", "return_visit"):
                self.env["his.hr.deadline"]._his_sync(leave, kind, False, leave.employee_id)

    def _his_plan_return(self):
        """Arret assez long : visite de reprise a l'echeancier et retour prepare
        par la responsable, J-5 (W2-03 Δ7, Δ9)."""
        lead = self._his_param("return_visit_days", 5)
        for leave in self.sudo():
            leave_type = leave.holiday_status_id
            if not leave_type.his_return_visit or leave.number_of_days < leave_type.his_return_min_days:
                continue
            company = leave.employee_id.company_id or self.env.company
            self.env["his.hr.deadline"]._his_sync(
                leave,
                "return_visit",
                leave.request_date_to,
                leave.employee_id,
                owner=company._his_hr_user("admin"),
                alert_days=lead,
            )
            manager = leave.employee_id.parent_id.user_id or company._his_hr_user("head")
            leave.activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=leave.request_date_to - timedelta(days=lead),
                summary=manager._his_lang_env()._("Prepare the return of %s", leave.employee_id.name),
                user_id=manager.id,
            )

    # --- Registre (refonte RH etape 2) -----------------------------------------

    @api.depends("employee_id", "holiday_status_id", "state", "number_of_days", "number_of_hours")
    @api.depends_context("uid")
    def _compute_his_registre(self):
        hours = self._his_param("leave_approval_hours", 48)
        for leave in self:
            # Une demande enregistree est deja deduite du solde virtuel ; une
            # nouvelle ne l'est pas encore.
            # shortcut: dates changees sur une demande enregistree = solde mis a
            # jour a l'enregistrement seulement ; a revoir si on l'affiche en saisie.
            counted = bool(leave._origin.id) and leave.state in ("confirm", "validate1", "validate")
            # Un type compte en heures a un solde en heures.
            asked = leave.number_of_hours if leave.leave_type_request_unit == "hour" else leave.number_of_days
            leave.his_balance_after = leave.virtual_remaining_leaves - (0 if counted else asked)
            leave.his_duration_label = leave._his_duration_label()
            leave.his_next_step = leave._his_next_step(hours)

    def _his_duration_label(self):
        if self.leave_type_request_unit == "hour":
            return self.duration_display
        days = self.number_of_days
        if days == 0.5:
            return _("Half a day")
        if days == 1:
            return _("1 day")
        return _("%s days", formatLang(self.env, days, digits=1 if days % 1 else 0))

    def _his_next_step(self, hours):
        """Qui decide, et ce qui se passe sans reponse (relance du cron)."""
        if self.state not in ("confirm", "validate1") or not self.holiday_status_id or not self.employee_id:
            return False
        if self.validation_type == "no_validation":
            return _("This leave is recorded without approval.")
        # Le salarie ne lit pas la fiche de son responsable : les noms seulement.
        approvers = self.sudo()._get_responsible_for_approval()
        if self.env.user in approvers:
            return _("You decide on this request.")
        names = ", ".join(approvers.mapped("name")) or _("HR")
        if self.validation_type == "both" and self.state == "confirm" and not self._his_is_hr_leave():
            text = _("Approval by %s, then validation by HR.", names)
        else:
            text = _("Decision by %s.", names)
        if not self.his_escalated:
            text += " " + _("Without an answer within %s hours, a reminder is sent.", hours)
        if self.user_id == self.env.user:
            text += " " + _("You are notified of the decision.")
        return text

    # --- Approbation ----------------------------------------------------------

    def _his_is_hr_leave(self):
        """Conge de l'Administration RH ou de la Responsable RH : la direction en decide (2026-12-16)."""
        self.ensure_one()
        user = self.sudo().employee_id.user_id
        return bool(user) and user.has_group("his_hr_dossier.group_hr_admin")

    def _his_decider_refusal(self):
        """Pourquoi l'utilisateur ne decide pas de ce conge ; vide s'il le peut."""
        self.ensure_one()
        if self.sudo().employee_id.user_id == self.env.user:
            return _("You cannot decide on your own time off: another approver does it.")
        if self._his_is_hr_leave() and not self.env.user.has_group("his_hr_dossier.group_hr_director"):
            return _("The executive director decides on the time off of HR Administration and the HR Manager.")
        return False

    def _his_approved(self):
        return self.filtered(lambda lv: lv.state in ("validate1", "validate") and lv.validation_type != "no_validation")

    def _validate_leave_request(self):
        # L'assistant « Demandes multiples » l'appelle sur tout : une demande en attente n'est pas une absence.
        return super(HrLeave, self.filtered(lambda lv: lv.state == "validate"))._validate_leave_request()

    def _his_check_decider(self):
        for leave in self:
            refusal = leave._his_decider_refusal()
            if refusal:
                raise UserError(refusal)

    def _check_approval_update(self, state, raise_if_not_possible=True):
        if self.env.su or state not in DECISIONS:
            return super()._check_approval_update(state, raise_if_not_possible)
        others = self
        for leave in self.filtered(lambda lv: lv.validation_type != "no_validation"):
            refusal = leave._his_decider_refusal()
            if not refusal and leave._his_is_hr_leave():
                # Le coeur ne connait pas la direction : ses etapes sont celles d'ici.
                others -= leave
                if state not in DIRECTOR_STEPS.get(leave.state, ()):
                    refusal = _("This step is not possible for this time off.")
            if refusal:
                if raise_if_not_possible:
                    raise UserError(refusal)
                return False
        return super(HrLeave, others)._check_approval_update(state, raise_if_not_possible) if others else True

    def _his_as_director(self, state):
        """Les conges de la RH, decides par la direction : en sudo (elle n'a aucun droit RH), a son nom."""
        if not self.env.su and self and all(lv._his_is_hr_leave() and not lv._his_decider_refusal() for lv in self):
            self._check_approval_update(state)
            return self.sudo()
        return self

    def _check_double_validation_rules(self, employees, state):
        # En sudo, _his_as_director a deja verifie qui decide ; le coeur ne regarde que les groupes RH.
        return None if self.env.su else super()._check_double_validation_rules(employees, state)

    @api.depends_context("uid")
    def _compute_description(self):
        res = super()._compute_description()
        if self.env.user.has_group("his_hr_dossier.group_hr_director"):
            # Qui decide lit le motif.
            for leave in self.filtered(lambda lv: lv._his_is_hr_leave()):
                leave.name = leave.sudo().private_name
        return res

    def action_approve(self, check_state=True):
        return super(HrLeave, self._his_as_director("validate")).action_approve(check_state=check_state)

    def _get_responsible_for_approval(self):
        if (
            self.state in ("confirm", "validate1")
            and self.validation_type != "no_validation"
            and self._his_is_hr_leave()
        ):
            return (self.employee_id.company_id or self.env.company)._his_hr_user("director")
        responsible = super()._get_responsible_for_approval()
        hr_step = self.validation_type == "hr" or (self.validation_type == "both" and self.state == "validate1")
        if not responsible and hr_step:
            # Une etape RH a toujours un destinataire : le titulaire Administration RH.
            responsible = (self.employee_id.company_id or self.env.company)._his_hr_user("admin")
        return responsible

    def action_his_refuse(self):
        """Les boutons Refuser des vues ouvrent l'assistant : tout refus a un
        motif (W2-01). action_refuse reste native pour les appels internes."""
        return {
            "type": "ir.actions.act_window",
            "name": _("Refuse Time Off"),
            "res_model": "his.hr.leave.refuse.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_leave_ids": [(6, 0, self.ids)]},
        }

    def action_refuse(self):
        reason = self.env.context.get("his_refuse_reason")
        res = super(HrLeave, self._his_as_director("refuse")).action_refuse()
        # Un refus sans motif (appel interne) efface celui d'un refus precedent.
        self.sudo().his_refuse_reason = reason or False
        if reason:
            for leave in self.sudo():
                partners = leave.employee_id.user_id.partner_id
                leave.message_post(
                    body=_("Refused: %s", reason),
                    partner_ids=partners.ids,
                    author_id=self.env.user.partner_id.id,
                )
        return res

    @api.model
    def _cron_his_approval_deadline(self):
        """Relance l'approbateur apres le delai, puis escalade a l'Administration RH."""
        hours = self._his_param("leave_approval_hours", 48)
        escalation = self._his_param("leave_escalation_hours", 48)
        now = fields.Datetime.now()
        waiting = self.sudo().search(
            [
                ("state", "in", ("confirm", "validate1")),
                ("create_date", "<=", now - timedelta(hours=hours)),
                ("his_escalated", "=", False),
            ]
        )
        for leave in waiting:
            name = leave.employee_id.name
            if not leave.his_reminded:
                for user in leave._get_responsible_for_approval():
                    leave.activity_schedule(
                        "mail.mail_activity_data_todo",
                        summary=user._his_lang_env()._("Reminder: approve the time off of %s", name),
                        user_id=user.id,
                    )
                leave.his_reminded = True
            elif leave.create_date <= now - timedelta(hours=hours + escalation):
                role = "director" if leave._his_is_hr_leave() else "admin"
                admin = (leave.employee_id.company_id or self.env.company)._his_hr_user(role)
                leave.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=admin._his_lang_env()._("Escalation: time off of %s waiting for approval", name),
                    user_id=admin.id,
                )
                leave.his_escalated = True

    # --- Titre de conge (W2-01 Δ6) -------------------------------------------

    def _action_validate(self, check_state=True):
        res = super()._action_validate(check_state=check_state)
        # Le titre de conge est pour les conges, pas pour un arret ni une visite.
        self.filtered(
            lambda lv: (
                lv.employee_id
                and not lv.holiday_status_id.his_certificate
                and lv.holiday_status_id.request_unit != "hour"
            )
        )._his_generate_certificate()
        self.filtered("employee_id")._his_plan_return()
        return res

    def _his_certificate_report(self):
        """The report of this leave's certificate. Hook: his_hr_documents prints HR's own form of the type."""
        self.ensure_one()
        return "his_hr_leave.action_report_leave_certificate"

    def _his_generate_certificate(self):
        doc_type = self.env.ref("his_hr_leave.doc_type_leave_certificate")
        template = self.env.ref("his_hr_leave.mail_template_leave_certificate")
        Report = self.env["ir.actions.report"]
        for leave in self.sudo():
            # Dans la langue du salarie, pas dans celle de qui approuve (ni d'une tache planifiee).
            emp = leave.employee_id
            lang = his_lang(self.env, emp.user_id.lang, emp.work_contact_id.lang)
            pdf = Report.with_context(lang=lang)._his_render_pdf(leave._his_certificate_report(), leave.ids)
            name = "%s - %s.pdf" % (self.with_context(lang=lang).env._("Leave certificate"), emp.name)
            vals = {"file": base64.b64encode(pdf), "file_name": name, "state": "accepted"}
            doc = leave.his_certificate_document_id
            if doc:
                doc.write(vals)
            else:
                doc = (
                    self.env["his.hr.document"]
                    .sudo()
                    .create(dict(vals, employee_id=leave.employee_id.id, type_id=doc_type.id, leave_id=leave.id))
                )
                leave.his_certificate_document_id = doc
            attachment = (
                self.env["ir.attachment"]
                .sudo()
                .create(
                    {"name": name, "datas": base64.b64encode(pdf), "res_model": "his.hr.document", "res_id": doc.id}
                )
            )
            template.sudo().with_context(lang=lang).send_mail(
                leave.id, email_values={"attachment_ids": [(4, attachment.id)]}
            )
