import logging
from datetime import timedelta

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_detached_mail, his_lang_id
from odoo.exceptions import AccessError, UserError, ValidationError

REASONS = [
    ("resignation", "Resignation"),
    ("contract_end", "End of Fixed-Term Contract"),
    ("trial_failed", "Unsuccessful Probation"),
    ("other", "Other"),
]
_logger = logging.getLogger(__name__)

OPEN_STATES = ("draft", "in_progress", "effective")
# Ce qu'une responsable d'equipe ecrit sur le depart d'un membre de son equipe ;
# l'IT ne fait que cocher la liste (line_ids : chaque ligne garde ses propres droits).
MANAGER_FIELDS = {"handover_note", "line_ids"}
IT_FIELDS = {"line_ids"}


# Poses par les boutons (sudo) : l'etat rend le depart effectif, le quitus et les pieces permettent de clore.
WORKFLOW_FIELDS = {
    "state",
    "clearance_validated_by_id",
    "clearance_validated_on",
    "notice_ack_id",
    "certificate_ack_id",
    "settlement_ack_id",
    "review_id",
    "exit_input_id",
}


class HisHrDeparture(models.Model):
    """Le depart (p.4) : tous les motifs convergent ici. Se termine par
    l'assistant de depart d'Odoo, pour que ses champs et l'archivage du compte
    restent ceux du coeur."""

    _name = "his.hr.departure"
    _description = "Departure"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "effective_date desc, id desc"

    name = fields.Char(compute="_compute_name")
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="restrict", tracking=True)
    reason = fields.Selection(REASONS, required=True, tracking=True)
    departure_reason_id = fields.Many2one("hr.departure.reason", compute="_compute_departure_reason_id", store=True)
    resignation_received_on = fields.Date(
        string="Resignation Received On", help="The date stamped on the letter: the legal starting point."
    )
    notice_days = fields.Integer(string="Notice (days)")
    effective_date = fields.Date(required=True, tracking=True)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("in_progress", "In Progress"),
            ("effective", "Effective"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )
    line_ids = fields.One2many("his.hr.departure.line", "departure_id", string="Checklist")
    clearance_validated_by_id = fields.Many2one("res.users", string="Clearance Validated By", readonly=True)
    clearance_validated_on = fields.Date(readonly=True)
    handover_note = fields.Html()
    exit_reason_id = fields.Many2one("his.hr.exit.reason", string="Main Exit Reason", groups="hr.group_hr_user")
    exit_input_id = fields.Many2one(
        "survey.user_input", string="Exit Interview", readonly=True, groups="his_hr_dossier.group_hr_head"
    )
    leave_balance_days = fields.Float(string="Leave Balance (days)", groups="hr.group_hr_user")
    overtime_hours = fields.Float(string="Unrecovered Overtime (hours)", groups="hr.group_hr_user")
    notice_ack_id = fields.Many2one("his.hr.acknowledgement", string="Notice", readonly=True)
    certificate_ack_id = fields.Many2one("his.hr.acknowledgement", string="Work Certificate", readonly=True)
    settlement_ack_id = fields.Many2one("his.hr.acknowledgement", string="Final Settlement Receipt", readonly=True)
    last_asset_reminder_on = fields.Date(readonly=True)
    review_id = fields.Many2one("his.hr.contract.review", readonly=True)
    cnas_exit_done = fields.Boolean(string="CNAS Exit Declared", compute="_compute_cnas_exit_done")

    @api.depends("employee_id", "reason")
    def _compute_name(self):
        labels = dict(self._fields["reason"]._description_selection(self.env))
        for dep in self:
            dep.name = "%s - %s" % (dep.employee_id.name or "", labels.get(dep.reason, ""))

    @api.depends("reason")
    def _compute_departure_reason_id(self):
        for dep in self:
            dep.departure_reason_id = dep.reason and self.env.ref("his_hr_lifecycle.departure_reason_%s" % dep.reason)

    def _compute_cnas_exit_done(self):
        for dep in self:
            dep.cnas_exit_done = dep._his_cnas_exit().state == "done"

    @api.constrains("reason", "resignation_received_on")
    def _check_resignation_date(self):
        for dep in self:
            if dep.reason == "resignation" and not dep.resignation_received_on:
                raise ValidationError(_("A resignation needs the date it was received: it starts the notice."))

    @api.constrains("employee_id", "state")
    def _check_one_open_departure(self):
        for dep in self.filtered(lambda d: d.state in OPEN_STATES):
            if self.search_count(
                [("employee_id", "=", dep.employee_id.id), ("state", "in", OPEN_STATES), ("id", "!=", dep.id)]
            ):
                raise ValidationError(_("%s already has a departure under way.", dep.employee_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        departures = super().create(vals_list)
        if not self.env.su and any(
            dep.state != "draft" or any(dep[f] for f in WORKFLOW_FIELDS - {"state"}) for dep in departures.sudo()
        ):
            raise AccessError(_("A departure moves through its buttons only."))
        return departures

    def write(self, vals):
        user = self.env.user
        if not self.env.su and (
            WORKFLOW_FIELDS & vals.keys() or ("employee_id" in vals and self.filtered(lambda d: d.state != "draft"))
        ):
            raise AccessError(_("A departure moves through its buttons only."))
        if not self.env.su and not user.has_group("hr.group_hr_user"):
            allowed = MANAGER_FIELDS if user.has_group("his_hr_dossier.group_hr_team_manager") else IT_FIELDS
            if set(vals) - allowed:
                raise AccessError(_("A team manager only writes the handover note and ticks the checklist."))
        res = super().write(vals)
        if "effective_date" in vals:
            # Les taches des roles tombent a la date effective : elles la suivent.
            for dep in self.filtered(lambda d: d.state == "in_progress"):
                dep.sudo().activity_ids.write({"date_deadline": dep.effective_date})
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft_or_cancelled(self):
        if self.filtered(lambda d: d.state not in ("draft", "cancelled")):
            raise UserError(_("Cancel a departure instead of deleting it."))

    # --- Outils -----------------------------------------------------------------

    def _his_manager_user(self):
        return self.employee_id.sudo().parent_id.user_id.filtered("active") or self._his_company()._his_hr_user("head")

    def _his_company(self):
        return self.employee_id.company_id or self.env.company

    def _his_task(self, user, summary, date=None):
        self.activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date or fields.Date.today()
        )

    def _his_letter(self, name, report):
        return self.env["his.hr.acknowledgement"]._his_request(self, name, report, self.employee_id)

    def _his_certificate_report(self):
        """The work certificate given at the effective date. Hook: his_hr_documents prints HR's own form."""
        return "his_hr_lifecycle.report_departure_work_certificate"

    # --- Enregistrement -----------------------------------------------------------

    def action_register(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration registers a departure."))
        Line = self.env["his.hr.departure.line"].sudo()
        for dep in self.filtered(lambda d: d.state == "draft").sudo():
            emp = dep.employee_id
            company = dep._his_company()
            lots = self.env["stock.lot"].sudo().search([("his_holder_employee_id", "=", emp.id)])
            # Les objets sans numero de serie remis a l'arrivee ; les actifs suivis
            # viennent du detenteur du lot, jamais deux fois.
            free = (
                self.env["his.hr.asset.line"]
                .sudo()
                .search(
                    [
                        ("employee_id", "=", emp.id),
                        ("lot_id", "=", False),
                        ("handed_on", "!=", False),
                        ("returned_on", "=", False),
                    ]
                )
            )
            Line.create(
                [{"departure_id": dep.id, "kind": "asset", "name": lot.display_name, "lot_id": lot.id} for lot in lots]
                + [
                    {"departure_id": dep.id, "kind": "asset", "name": item.name, "asset_line_id": item.id}
                    for item in free
                ]
                + [
                    {"departure_id": dep.id, "kind": "access", "access": key, "name": label}
                    for key, label in Line._his_access_labels()
                ]
                + [{"departure_id": dep.id, "kind": "handover", "name": _("Handover of files and ongoing work")}]
            )
            if dep.review_id.ack_id:
                notice = dep.review_id.ack_id
            elif dep.reason == "resignation":
                notice = dep._his_letter(
                    _("Reply to your resignation"), "his_hr_lifecycle.report_departure_resignation_reply"
                )
            else:
                notice = dep._his_letter(_("Notice of end of contract"), "his_hr_lifecycle.report_departure_end_notice")
            dep.write({"notice_ack_id": notice.id, "state": "in_progress"})
            # Chaque resume dans la langue de sa destinataire.
            manager, it, payroll = dep._his_manager_user(), company._his_hr_user("it"), company._his_hr_user("payroll")
            dep._his_task(
                manager,
                manager._his_lang_env()._("Organise the handover and check the return of assets"),
                dep.effective_date,
            )
            dep._his_task(it, it._his_lang_env()._("Revoke accesses on the effective date"), dep.effective_date)
            dep._his_task(payroll, payroll._his_lang_env()._("Prepare the final settlement"), dep.effective_date)
            dep._his_send_exit_interview()

    def _his_send_exit_interview(self):
        survey = self.env.ref("his_hr_lifecycle.survey_exit_interview").sudo()
        emp = self.employee_id.sudo()
        email = emp.private_email or emp.work_email
        answer = survey._create_answer(
            email=email or False,
            check_attempts=False,
            lang_id=his_lang_id(self.env, emp.user_id.lang, emp.work_contact_id.lang),
        )
        self.exit_input_id = answer
        if email:
            link = answer.get_base_url() + answer.get_start_url()
            # Le lien ouvre les reponses : jamais dans l'historique du depart, que lisent la
            # responsable, l'informatique et la paie.
            self.env["mail.mail"].sudo().create(
                his_detached_mail(
                    self._his_company()._his_hr_user("admin"),
                    subject=_("Your exit interview"),
                    email_to=email,
                    body_html=Markup("<p>%s</p><p><a href='%s'>%s</a></p>")
                    % (_("Please tell us why you are leaving. Your answers stay confidential."), link, _("Answer")),
                    auto_delete=True,
                )
            )

    # --- Quitus -------------------------------------------------------------------

    def action_validate_clearance(self):
        for dep in self:
            if dep.state not in ("in_progress", "effective"):
                raise UserError(_("The clearance is validated once the departure is registered."))
            is_manager = self.env.user in dep.employee_id.sudo().parent_id.user_id
            if not (self.env.su or is_manager or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
                raise AccessError(_("Only the employee's manager or HR Administration validates the clearance."))
            assets = dep.sudo().line_ids.filtered(lambda line: line.kind == "asset")
            if assets.filtered(lambda line: not line.done):
                raise UserError(_("Every asset must be returned before the clearance."))
            self.env["his.hr.asset.line"].sudo().search(
                [
                    ("employee_id", "=", dep.employee_id.id),
                    ("lot_id", "in", assets.lot_id.ids),
                    ("returned_on", "=", False),
                ]
            ).returned_on = fields.Date.today()
            assets.lot_id.his_holder_employee_id = False
            dep.sudo().write({"clearance_validated_by_id": self.env.uid, "clearance_validated_on": fields.Date.today()})

    # --- Passage quotidien ------------------------------------------------------------

    @api.model
    def _cron_departures(self, today=None):
        today = today or fields.Date.today()
        for dep in self.sudo().search([("state", "=", "in_progress"), ("effective_date", "<=", today)]):
            # Un depart en erreur (date, PDF) ne bloque pas tous les autres, chaque jour.
            try:
                with self.env.cr.savepoint():
                    dep._his_make_effective()
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Departure %s: could not make it effective", dep.id)
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.asset_reminder_days", 3) or 3)
        for dep in self.sudo().search([("state", "in", ("in_progress", "effective")), ("effective_date", "<=", today)]):
            admin = dep._his_company()._his_hr_user("admin")
            if not dep.line_ids.filtered(lambda line: line.kind == "asset" and not line.done):
                continue
            if dep.last_asset_reminder_on and dep.last_asset_reminder_on + timedelta(days=days) > today:
                continue
            dep._his_task(admin, admin._his_lang_env()._("Assets not returned by %s", dep.employee_id.name))
            dep._his_remind_employee()
            dep.last_asset_reminder_on = today

    def _his_remind_employee(self):
        emp = self.employee_id.sudo()
        email = emp.private_email or emp.work_email
        if email:
            self.env["mail.mail"].sudo().create(
                {
                    "subject": _("Assets to return"),
                    "email_to": email,
                    "body_html": Markup("<p>%s</p>")
                    % _("Some company assets are still to be returned. Please contact HR."),
                    "model": self._name,
                    "res_id": self.id,
                }
            )

    def _his_make_effective(self):
        """L'assistant du coeur : il archive le salarie, archive son compte
        seulement s'il n'est lie a aucun autre salarie actif, et pose les champs
        de depart natifs."""
        self.ensure_one()
        emp = self.employee_id
        user = emp.user_id
        wizard = (
            self.env["hr.departure.wizard"]
            .sudo()
            .with_context(employee_termination=True)
            .create(
                {
                    "employee_ids": [(6, 0, emp.ids)],
                    "departure_reason_id": self.departure_reason_id.id,
                    "departure_date": self.effective_date,
                    "remove_related_user": True,
                }
            )
        )
        wizard.action_register_departure()
        if user and not user.active:
            self.line_ids.filtered(lambda line: line.access == "odoo").write({"done": True})
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.cnas_exit_days", 10) or 10)
        self.env["his.hr.deadline"]._his_sync(self, "cnas_exit", self.effective_date + timedelta(days=days), emp)
        self.write(
            {
                "certificate_ack_id": self._his_letter(_("Work certificate"), self._his_certificate_report()).id,
                "settlement_ack_id": self._his_letter(
                    _("Final settlement receipt"), "his_hr_lifecycle.report_departure_settlement_receipt"
                ).id,
                "state": "effective",
            }
        )

    # --- Cloture ---------------------------------------------------------------------

    def _his_cnas_exit(self):
        return (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("res_model", "=", self._name), ("res_id", "=", self.id), ("kind", "=", "cnas_exit")], limit=1)
        )

    def action_cnas_exit_declared(self):
        user = self.env.user
        if not (user.has_group("his_hr_dossier.group_hr_admin") or user.has_group("his_hr_dossier.group_hr_payroll")):
            raise AccessError(_("Only HR Administration or Payroll declares the CNAS exit."))
        for dep in self:
            dep._his_cnas_exit().action_done()

    def action_close(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration closes a departure."))
        for dep in self.sudo():
            cnas_exit = dep._his_cnas_exit()
            missing = []
            if not dep.clearance_validated_on:
                missing.append(_("the clearance"))
            if not (dep.certificate_ack_id.is_done and dep.settlement_ack_id.is_done):
                missing.append(_("the acknowledged end-of-contract documents"))
            if not cnas_exit or cnas_exit.state != "done":
                missing.append(_("the CNAS exit declaration"))
            if missing:
                raise UserError(_("Still missing before closing: %s.", ", ".join(missing)))
            dep.state = "closed"
            # Dossier clos : plus aucune tache ne reste ouverte dessus.
            dep.activity_ids.action_feedback()

    def action_cancel(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration cancels a departure."))
        cancelled = self.filtered(lambda d: d.state in ("draft", "in_progress"))
        cancelled.sudo().write({"state": "cancelled"})
        cancelled.sudo().activity_ids.unlink()
        # Les lettres du depart lui-meme ; une lettre de fin venue d'une revue reste a la revue.
        self.env["his.hr.acknowledgement"].sudo().search(
            [("res_model", "=", self._name), ("res_id", "in", cancelled.ids)]
        )._his_cancel_pending()
