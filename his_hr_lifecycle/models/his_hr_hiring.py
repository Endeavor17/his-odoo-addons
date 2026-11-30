import logging
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

STATES = [
    ("draft", "Draft"),
    ("collecting", "Collecting Documents"),
    ("checking", "File Check"),
    ("contract", "Contract Sent"),
    ("signed", "Signed"),
    ("done", "Done"),
    ("cancelled", "Cancelled"),
]
# Etats ou le lien personnel de depot reste ouvert.
UPLOAD_STATES = ("collecting", "checking")


class HisHrHiring(models.Model):
    """L'embauche, de l'offre acceptee a la signature du contrat (p.2).

    Porte la personne et les conditions du contrat jusqu'a la signature : en
    Odoo 19 un hr.version exige un salarie, et creer un salarie emet un
    matricule (his_hr_base). Le matricule n'est donc emis qu'a la signature,
    comme pour un etudiant a l'encaissement."""

    _name = "his.hr.hiring"
    _description = "Hiring"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "start_date desc, id desc"

    # --- La personne --------------------------------------------------------
    name = fields.Char(string="Full Name", required=True, tracking=True)
    private_email = fields.Char(string="Personal Email", required=True)
    phone = fields.Char()
    image_1920 = fields.Image(string="Photo", max_width=1920, max_height=1920, help="Used for the badge.")
    person_id = fields.Many2one(
        "his.person", string="Person Record", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    suggested_person_id = fields.Many2one(
        "his.person", string="Looks Like", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    confirmed_new = fields.Boolean(
        string="Confirmed New Person", help="Tick when the suggested person is a namesake, not this person."
    )

    # --- Les conditions (p.2 Δ6) --------------------------------------------
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    job_id = fields.Many2one("hr.job", string="Job Position", required=True, tracking=True)
    department_id = fields.Many2one("hr.department")
    manager_id = fields.Many2one("hr.employee", string="Manager", tracking=True)
    contract_type_id = fields.Many2one("hr.contract.type", required=True)
    start_date = fields.Date(required=True, tracking=True)
    contract_end_date = fields.Date(string="Contract End Date")
    trial_end_date = fields.Date(string="End of Probation")
    wage = fields.Monetary(groups="his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll")
    resource_calendar_id = fields.Many2one("resource.calendar", string="Working Hours")
    cnas_eligible = fields.Boolean(
        string="CNAS Reduction Eligible", help="Opens the CNAS employer-contribution reduction file at signature."
    )

    # --- Le deroule ---------------------------------------------------------
    state = fields.Selection(STATES, default="draft", required=True, tracking=True, copy=False)
    document_ids = fields.One2many("his.hr.document", "hiring_id", string="Documents")
    missing_count = fields.Integer(string="Documents to Send", compute="_compute_missing_count")
    token = fields.Char(readonly=True, copy=False, index=True, groups="base.group_system")
    upload_url = fields.Char(compute="_compute_upload_url", groups="base.group_system")
    token_expires_on = fields.Date(string="Link Valid Until", readonly=True, copy=False)
    link_sent_on = fields.Date(readonly=True, copy=False)
    last_reminder_on = fields.Date(readonly=True, copy=False)
    escalated = fields.Boolean(readonly=True, copy=False)
    contract_ack_id = fields.Many2one("his.hr.acknowledgement", string="Contract", readonly=True, copy=False)
    employee_id = fields.Many2one("hr.employee", readonly=True, copy=False)
    setup_error = fields.Text(readonly=True, copy=False)

    _token_uniq = models.Constraint("unique(token)", "This link already exists.")

    @api.depends("document_ids.state")
    def _compute_missing_count(self):
        for hiring in self:
            hiring.missing_count = len(
                hiring.sudo().document_ids.filtered(lambda d: d.state in ("missing", "rejected"))
            )

    def _compute_upload_url(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        for hiring in self:
            token = hiring.sudo().token
            hiring.upload_url = "%s/his/hr/hiring/%s" % (base, token) if token else False

    @api.constrains("contract_type_id", "contract_end_date", "start_date", "trial_end_date")
    def _check_dates(self):
        cdd = self.env.ref("his_hr_base.contract_type_dz_cdd", raise_if_not_found=False)
        for hiring in self:
            if hiring.contract_type_id == cdd and not hiring.contract_end_date:
                raise ValidationError(_("A fixed-term contract needs its end date."))
            for end in (hiring.contract_end_date, hiring.trial_end_date):
                if end and hiring.start_date and end <= hiring.start_date:
                    raise ValidationError(_("End dates must come after the start date."))

    # --- Outils ---------------------------------------------------------------

    def _his_param(self, key, default):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default) or default)

    def _his_check_admin(self):
        if not self.env.su and not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration runs a hiring."))

    def _his_task(self, user, summary, date_deadline=None):
        """Une tache par resume : rejouer une etape ne la duplique pas."""
        self.ensure_one()
        hiring = self.sudo()
        if hiring.activity_ids.filtered(lambda a: a.summary == summary and a.user_id == user):
            return
        hiring.activity_schedule(
            "mail.mail_activity_data_todo", date_deadline=date_deadline, summary=summary, user_id=user.id
        )

    def _his_missing_document_types(self):
        self.ensure_one()
        required = self.env["his.hr.document.type"].sudo()._his_required("hiring", self.contract_type_id)
        return required - self.sudo().document_ids.filtered(lambda d: d.state == "accepted").type_id

    def _his_link_valid(self):
        self.ensure_one()
        return self.state in UPLOAD_STATES and bool(
            self.token_expires_on and self.token_expires_on >= fields.Date.today()
        )

    # --- Demarrage --------------------------------------------------------------

    @api.model
    def _his_create_from_vals(self, vals):
        """Point d'entree du recrutement (PR 3) : une offre acceptee devient une embauche."""
        hiring = self.sudo().create(vals)
        hiring.action_start()
        return hiring.with_env(self.env)

    def action_use_suggested_person(self):
        self._his_check_admin()
        for hiring in self.sudo().filtered("suggested_person_id"):
            hiring.write({"person_id": hiring.suggested_person_id.id, "suggested_person_id": False})

    def _his_link_person(self):
        """La meme personne, jamais une seconde fiche : le matcheur du
        referentiel propose, un humain confirme (his_person_core)."""
        self.ensure_one()
        hiring = self.sudo()
        if hiring.person_id:
            return True
        Person = self.env["his.person"].sudo()
        if not hiring.confirmed_new:
            match = Person._find_or_flag_match(
                {"name": hiring.name, "email": hiring.private_email, "phone": hiring.phone}, types=None
            )
            if match["person"]:
                # Pas d'exception : elle annulerait la suggestion qu'on veut montrer.
                hiring.suggested_person_id = match["person"]
                return False
        hiring.person_id = Person.create(
            {
                "name": hiring.name,
                "email_personnel": hiring.private_email,
                "phone": hiring.phone,
                "type_personne": "candidat",
                "source_system": "odoo_hr",
                "match_method": "new",
            }
        )
        return True

    def action_start(self):
        self._his_check_admin()
        for hiring in self:
            if hiring.state != "draft":
                raise UserError(_("This hiring has already started."))
            if not hiring._his_link_person():
                person = hiring.sudo().suggested_person_id
                return {
                    "type": "ir.actions.client",
                    "tag": "display_notification",
                    "params": {
                        "type": "warning",
                        "sticky": True,
                        "title": _("Already in the register?"),
                        "message": _(
                            "%(name)s looks like %(person)s (%(matricule)s). Use that person, or tick "
                            "“Confirmed New Person” if it is a namesake, then start again.",
                            name=hiring.name,
                            person=person.display_name,
                            matricule=person.matricule_institutionnel or _("no registration number yet"),
                        ),
                        "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                    },
                }
            person = hiring.sudo().person_id
            busy = self.env["hr.employee"].sudo().search([("person_id", "=", person.id)], limit=1)
            if busy:
                raise UserError(_("%s is already an active employee: no second hiring.", busy.name))
            Doc = self.env["his.hr.document"].sudo()
            for doc_type in hiring._his_missing_document_types() - hiring.sudo().document_ids.type_id:
                Doc.create({"hiring_id": hiring.id, "type_id": doc_type.id})
            hiring.sudo().write(dict(hiring._his_new_token_vals(), state="collecting"))
            hiring._his_send("his_hr_lifecycle.mail_template_hiring_upload")
            hiring._his_check_complete()

    def _his_new_token_vals(self):
        return {
            "token": secrets.token_urlsafe(32),
            "token_expires_on": fields.Date.today() + timedelta(days=self._his_param("ack_expiry_days", 30)),
            "link_sent_on": fields.Date.today(),
            "last_reminder_on": False,
            "escalated": False,
        }

    def _his_send(self, template_xmlid):
        template = self.env.ref(template_xmlid).sudo()
        for hiring in self:
            template.send_mail(hiring.id)

    def action_resend_link(self):
        self._his_check_admin()
        for hiring in self.filtered(lambda h: h.state in UPLOAD_STATES):
            hiring.sudo().write(hiring._his_new_token_vals())
            hiring._his_send("his_hr_lifecycle.mail_template_hiring_upload")

    def action_cancel(self):
        self._his_check_admin()
        self.filtered(lambda h: h.state not in ("signed", "done")).sudo().write({"state": "cancelled", "token": False})

    # --- Pieces ------------------------------------------------------------------

    def _his_is_complete(self):
        self.ensure_one()
        hiring = self.sudo()
        return bool(hiring.image_1920) and not hiring.document_ids.filtered(
            lambda d: d.state in ("missing", "rejected")
        )

    def _his_check_complete(self):
        """Toutes les pieces deposees et la photo : le controle RH commence (p.2 Δ5)."""
        for hiring in self.sudo().filtered(lambda h: h.state == "collecting"):
            if hiring._his_is_complete():
                hiring.state = "checking"
                hiring._his_task(hiring.company_id._his_hr_user("admin"), _("Check the file of %s", hiring.name))

    def _his_reopen(self):
        """Une piece refusee : la recrue doit en renvoyer une, le lien reste ouvert."""
        self.sudo().filtered(lambda h: h.state == "checking").state = "collecting"

    def write(self, vals):
        res = super().write(vals)
        if "image_1920" in vals:
            self._his_check_complete()
        return res

    @api.model
    def _cron_hiring_followup(self, today=None):
        """Relance la recrue tous les N jours tant qu'il manque une piece, et
        previent une fois l'Administration RH passe le delai d'escalade."""
        today = today or fields.Date.today()
        every = self._his_param("hiring_reminder_days", 3)
        escalate_after = self._his_param("hiring_escalation_days", 6)
        for hiring in self.sudo().search([("state", "=", "collecting"), ("link_sent_on", "!=", False)]):
            try:
                with self.env.cr.savepoint():
                    if hiring._his_is_complete():
                        continue
                    if (hiring.last_reminder_on or hiring.link_sent_on) + timedelta(days=every) <= today:
                        hiring._his_send("his_hr_lifecycle.mail_template_hiring_reminder")
                        hiring.last_reminder_on = today
                    if not hiring.escalated and hiring.link_sent_on + timedelta(days=escalate_after) <= today:
                        hiring._his_task(
                            hiring.company_id._his_hr_user("admin"),
                            _("Documents still missing from %s", hiring.name),
                        )
                        hiring.escalated = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Hiring %s: follow-up failed", hiring.id)
