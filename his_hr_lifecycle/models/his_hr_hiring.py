import logging
import secrets
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_detached_mail, his_lang, his_lang_id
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
# Ce que l'IT ecrit sur une embauche : la liste du materiel remis, rien d'autre.
IT_FIELDS = {"asset_line_ids", "message_main_attachment_id"}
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
    medical_notified = fields.Boolean(readonly=True, copy=False)
    asset_line_ids = fields.One2many("his.hr.asset.line", "hiring_id", string="Assets Handed Over")
    followup_ids = fields.One2many(
        "his.hr.followup", "hiring_id", string="Follow-ups", groups="his_hr_dossier.group_hr_talent"
    )
    handover_ack_id = fields.Many2one("his.hr.acknowledgement", string="Asset Receipt", readonly=True, copy=False)
    medical_emails = fields.Char(compute="_compute_medical_emails")
    medical_visit_date = fields.Date(compute="_compute_medical_visit_date")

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

    def _compute_medical_emails(self):
        for hiring in self:
            h = hiring.sudo()
            users = h._his_manager_user() | h.company_id._his_hr_user("attendance")
            hiring.medical_emails = ",".join(filter(None, [h.private_email, *users.mapped("email")]))

    @api.depends("start_date")
    def _compute_medical_visit_date(self):
        days = self._his_param("medical_visit_days", 30)
        for hiring in self:
            hiring.medical_visit_date = hiring.start_date and hiring.start_date + timedelta(days=days)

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

    def _his_task(self, user, summary, date_deadline=None, note=None):
        """Une tache par resume : rejouer une etape ne la duplique pas."""
        self.ensure_one()
        hiring = self.sudo()
        if hiring.activity_ids.filtered(lambda a: a.summary == summary and a.user_id == user):
            return
        hiring.activity_schedule(
            "mail.mail_activity_data_todo", date_deadline=date_deadline, summary=summary, note=note, user_id=user.id
        )

    def _his_manager_user(self):
        self.ensure_one()
        return self.manager_id.sudo().user_id.filtered("active") or self.company_id._his_hr_user("head")

    # Resumes des taches qu'on ferme ou dedoublonne : rendus dans la langue de
    # la personne assignee, a la creation comme a la fermeture. Rendus dans la
    # langue de l'appelant, ils ne se retrouvaient plus d'une etape a l'autre
    # (depot en anglais depuis le navigateur, fermeture depuis l'interface RH).
    def _his_summary_check(self):
        return _("Check the file of %s", self.name)

    def _his_summary_missing(self):
        return _("Documents still missing from %s", self.name)

    def _his_summary_no_cohort(self):
        return _("No induction cohort with free seats after %s", fields.Date.to_string(self.start_date))

    def _his_summary_cancelled_cohort(self):
        return _("Induction registration of %s was cancelled: enrol by hand", self.name)

    def _his_summary_for(self, user, method):
        return getattr(self.with_context(lang=user.lang or self.env.lang), method)()

    def _his_task_for(self, user, method, date_deadline=None):
        self._his_task(user, self._his_summary_for(user, method), date_deadline)

    def _his_close_task(self, method):
        """L'etape est finie : sa tache se ferme (marquee faite, pas supprimee)."""
        for hiring in self.sudo():
            hiring.activity_ids.filtered(
                lambda a, h=hiring: a.summary == h._his_summary_for(a.user_id, method)
            ).action_feedback()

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

    @api.model
    def _his_match_person(self, name, email, phone, confirmed_new):
        """La meme personne, jamais une seconde fiche : le matcheur du
        referentiel propose, un humain confirme (his_person_core). Rend
        (personne creee, vide) ou (vide, personne suggeree). Partage avec le
        recrutement (his_hr_recruitment)."""
        Person = self.env["his.person"].sudo()
        if not confirmed_new:
            match = Person._find_or_flag_match({"name": name, "email": email, "phone": phone}, types=None)
            if match["person"]:
                return Person, match["person"]
        person = Person.create(
            {
                "name": name,
                "email_personnel": email,
                "phone": phone,
                "type_personne": "candidat",
                "source_system": "odoo_hr",
                "match_method": "new",
            }
        )
        return person, Person

    def _his_link_person(self):
        self.ensure_one()
        hiring = self.sudo()
        if hiring.person_id:
            return True
        person, suggested = self._his_match_person(
            hiring.name, hiring.private_email, hiring.phone, hiring.confirmed_new
        )
        if suggested:
            # Pas d'exception : elle annulerait la suggestion qu'on veut montrer.
            hiring.suggested_person_id = suggested
            return False
        hiring.person_id = person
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
                            matricule=person.matricule_affiche or _("no registration number yet"),
                        ),
                        "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                    },
                }
            person = hiring.sudo().person_id
            busy = self.env["hr.employee"].sudo().search([("person_id", "=", person.id)], limit=1)
            if busy:
                raise UserError(_("%s is already an active employee: no second hiring.", busy.name))
            under_way = self.sudo().search_count(
                [
                    ("person_id", "=", person.id),
                    ("id", "!=", hiring.id),
                    ("state", "in", ("collecting", "checking", "contract", "signed")),
                ]
            )
            if under_way:
                raise UserError(_("%s already has a hiring under way.", hiring.name))
            Doc = self.env["his.hr.document"].sudo()
            for doc_type in hiring._his_missing_document_types() - hiring.sudo().document_ids.type_id:
                Doc.create({"hiring_id": hiring.id, "type_id": doc_type.id})
            hiring.sudo().write(dict(hiring._his_new_token_vals(), state="collecting"))
            hiring._his_send("his_hr_lifecycle.mail_template_hiring_upload", detach=True)
            hiring._his_check_complete()

    def _his_new_token_vals(self):
        return {
            "token": secrets.token_urlsafe(32),
            "token_expires_on": fields.Date.today() + timedelta(days=self._his_param("ack_expiry_days", 30)),
            "link_sent_on": fields.Date.today(),
            "last_reminder_on": False,
            "escalated": False,
        }

    def _his_send(self, template_xmlid, detach=False):
        """`detach` : le lien de depot ouvre le dossier de la recrue, il ne passe pas par
        l'historique de l'embauche."""
        template = self.env.ref(template_xmlid).sudo()
        for hiring in self:
            values = his_detached_mail(hiring.company_id._his_hr_user("admin")) if detach else None
            template.with_context(lang=his_lang(self.env)).send_mail(hiring.id, email_values=values)

    def action_resend_link(self):
        self._his_check_admin()
        for hiring in self.filtered(lambda h: h.state in UPLOAD_STATES):
            hiring.sudo().write(hiring._his_new_token_vals())
            hiring._his_send("his_hr_lifecycle.mail_template_hiring_upload", detach=True)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft_or_cancelled(self):
        # Les pieces passees au salarie gardent leur lien vers l'embauche
        # (cascade) : supprimer une embauche signee viderait son dossier.
        if self.filtered(lambda h: h.state not in ("draft", "cancelled")):
            raise UserError(_("Only a draft or cancelled hiring can be deleted."))

    def action_cancel(self):
        self._his_check_admin()
        cancelled = self.filtered(lambda h: h.state not in ("signed", "done")).sudo()
        cancelled.write({"state": "cancelled", "token": False})
        # Le contrat envoye ne doit plus pouvoir etre signe (relecture PR 2).
        cancelled.contract_ack_id._his_cancel_pending()

    def action_mark_done(self):
        """Embauche sans materiel a remettre : la RH la clot a la main."""
        self._his_check_admin()
        for hiring in self.sudo():
            if hiring.state != "signed" or not hiring.employee_id or hiring.setup_error:
                raise UserError(_("Only a signed hiring whose employee exists can be closed."))
            if hiring.asset_line_ids:
                raise UserError(_("Hand over the listed assets: the receipt closes the hiring."))
            hiring.state = "done"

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
                hiring._his_close_task("_his_summary_missing")
                hiring._his_task_for(hiring.company_id._his_hr_user("admin"), "_his_summary_check")

    def _his_reopen(self):
        """Une piece refusee : la recrue doit en renvoyer une, le lien reste ouvert."""
        self.sudo().filtered(lambda h: h.state == "checking").state = "collecting"

    def write(self, vals):
        if not self.env.su and not self.env.user.has_group("his_hr_dossier.group_hr_admin") and set(vals) - IT_FIELDS:
            raise AccessError(_("IT only records the assets handed over on a hiring."))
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
                    # Lien expire : relancer n'enverrait qu'un lien mort, l'escalade suffit.
                    expired = hiring.token_expires_on and hiring.token_expires_on < today
                    if (
                        not expired
                        and (hiring.last_reminder_on or hiring.link_sent_on) + timedelta(days=every) <= today
                    ):
                        hiring._his_send("his_hr_lifecycle.mail_template_hiring_reminder", detach=True)
                        hiring.last_reminder_on = today
                    if not hiring.escalated and hiring.link_sent_on + timedelta(days=escalate_after) <= today:
                        hiring._his_task_for(hiring.company_id._his_hr_user("admin"), "_his_summary_missing")
                        hiring.escalated = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Hiring %s: follow-up failed", hiring.id)

    # --- Contrat et signature (p.2 Δ6) -----------------------------------------

    def action_send_contract(self):
        self._his_check_admin()
        Ack = self.env["his.hr.acknowledgement"]
        for hiring in self:
            if hiring.state != "checking":
                raise UserError(_("The contract is sent once the file is complete."))
            if hiring._his_missing_document_types() or hiring.sudo().document_ids.filtered(
                lambda d: d.state != "accepted"
            ):
                raise UserError(_("Accept every document of %s before sending the contract.", hiring.name))
            ack = Ack._his_request(
                hiring,
                _("Employment Contract - %s", hiring.name),
                hiring._his_contract_report(),
                signer_name=hiring.name,
                signer_email=hiring.private_email,
            )
            hiring.sudo().write({"contract_ack_id": ack.id, "state": "contract", "token": False})
            hiring._his_close_task("_his_summary_check")

    def _his_contract_report(self):
        """The contract sent for signature. Hook: his_hr_documents prints HR's own contract."""
        return "his_hr_lifecycle.report_employment_contract"

    def _his_on_acknowledged(self, ack):
        """Contrat signe (lien ou scan) : le declencheur unique. La signature
        est acquise quoi qu'il arrive ensuite ; une mise en place qui echoue
        est montree a la RH et se relance, jamais une page en erreur."""
        for hiring in self.sudo():
            if ack == hiring.handover_ack_id and hiring.state == "signed":
                hiring.state = "done"
                continue
            if ack != hiring.contract_ack_id or hiring.state != "contract":
                continue
            hiring.state = "signed"
            try:
                with self.env.cr.savepoint():
                    hiring._his_setup()
            except Exception as error:  # pylint: disable=broad-exception-caught
                _logger.exception("Hiring %s: setup after signature failed", hiring.id)
                hiring.setup_error = str(error)
                admin = hiring.company_id._his_hr_user("admin")
                hiring._his_task(
                    admin, admin._his_lang_env()._("Setup after signature failed for %s: fix and retry", hiring.name)
                )

    def action_retry_setup(self):
        self._his_check_admin()
        for hiring in self.sudo().filtered(lambda h: h.state == "signed" and h.setup_error):
            hiring.setup_error = False
            hiring._his_setup()

    def _his_version_vals(self):
        self.ensure_one()
        vals = {
            "contract_type_id": self.contract_type_id.id,
            "contract_date_start": self.start_date,
            "contract_date_end": self.contract_end_date,
            "trial_date_end": self.trial_end_date,
            "wage": self.wage,
            "job_id": self.job_id.id,
            "department_id": self.department_id.id,
        }
        if self.resource_calendar_id:
            vals["resource_calendar_id"] = self.resource_calendar_id.id
        return vals

    def _his_create_employee(self):
        """Le salarie, sur la fiche personne EXISTANTE. Un ancien salarie est
        reintegre : meme fiche employe, nouvelle version de contrat (le modele
        d'Odoo 19), jamais un second employe."""
        self.ensure_one()
        Employee = self.env["hr.employee"].sudo()
        person = self.person_id
        # Un salarie cree par un autre chemin depuis le depart : jamais deux
        # employes actifs pour une personne (devient une erreur de mise en place).
        active = Employee.search([("person_id", "=", person.id)], limit=1)
        if active:
            raise UserError(_("%s is already an active employee: the hiring cannot create a second one.", active.name))
        common = {"private_email": self.private_email, "parent_id": self.manager_id.id}
        if self.image_1920:
            common["image_1920"] = self.image_1920
        former = Employee.with_context(active_test=False).search(
            [("person_id", "=", person.id), ("active", "=", False)], order="id desc", limit=1
        )
        if former:
            common["company_id"] = self.company_id.id
            former.action_unarchive()
            former.write(common)
            # Datee d'aujourd'hui, comme la version d'un premier contrat : elle
            # devient la version courante tout de suite, et l'echeancier (lu sur
            # la version courante) voit deja la fin d'essai et la fin de CDD.
            # Les dates du contrat, elles, restent celles de l'embauche.
            version = former.create_version(dict(self._his_version_vals(), date_version=fields.Date.today()))
            # create_version rend la version existante sans l'ecrire si la date est deja prise
            version.write(self._his_version_vals())
            return former
        return Employee.create(
            dict(
                self._his_version_vals(),
                **common,
                name=self.name,
                person_id=person.id,
                work_contact_id=person.partner_id.id,
                company_id=self.company_id.id,
            )
        )

    def _his_move_documents(self, employee):
        """Le classement numerique (Adm. 5) : les pieces passent au salarie. Un
        salarie reintegre qui a deja une piece du meme type la voit remplacee
        par la nouvelle, verifiee a l'embauche."""
        existing = {d.type_id: d for d in employee.sudo().his_document_ids}
        for doc in self.document_ids.filtered(lambda d: not d.employee_id):
            old = existing.get(doc.type_id)
            if old:
                old.write(
                    {
                        "file": doc.file,
                        "file_name": doc.file_name,
                        "state": doc.state,
                        "checked_by_id": doc.checked_by_id.id,
                        "checked_on": doc.checked_on,
                        "reject_reason": False,
                    }
                )
                doc.unlink()
            else:
                doc.employee_id = employee

    def _his_setup(self):
        """Tout ce que declenche la signature (spec 6.3 etape 4). Chaque pas
        est idempotent : une relance ne cree rien deux fois."""
        self.ensure_one()
        hiring = self.sudo()
        person = hiring.person_id
        if person.type_personne == "candidat":
            person.type_personne = "employe"
        person._his_attribuer_matricule(sequence_date=hiring.start_date)
        employee = hiring.employee_id or hiring._his_create_employee()
        hiring.employee_id = employee
        hiring._his_move_documents(employee)
        hiring.contract_ack_id.employee_id = employee

        self.env["his.hr.deadline"]._his_sync(hiring, "medical_visit", hiring.medical_visit_date, employee)
        if not hiring.medical_notified:
            hiring._his_send("his_hr_lifecycle.mail_template_hiring_medical")
            hiring.medical_notified = True

        company = hiring.company_id
        start = hiring.start_date
        name = hiring.name
        # Chaque resume dans la langue de sa destinataire, pas dans celle du
        # navigateur qui signe (recette staging 2026-11-30).
        tasks = [
            (company._his_hr_user("it"), lambda env: env._("Badge, accounts and equipment for %s", name)),
            (
                hiring._his_manager_user(),
                lambda env: env._("Prepare the welcome of %s: 30-60-90 day plan and a buddy", name),
            ),
            (company._his_hr_user("attendance"), lambda env: env._("Set the working schedule of %s", name)),
            (
                company._his_hr_user("payroll"),
                lambda env: env._("Create %s in PC Paie and declare the CNAS affiliation", name),
            ),
        ]
        for user, render in tasks:
            hiring._his_task(user, render(user._his_lang_env()), start)
        if hiring.cnas_eligible:
            self.env["his.hr.cnas.reduction"]._his_open_for(employee, start)
        hiring._his_enrol_next_cohort()

    # --- Integration (p.3) ----------------------------------------------------

    def _his_registration(self):
        self.ensure_one()
        return (
            self.env["event.registration"]
            .sudo()
            .search([("his_hiring_id", "=", self.id), ("state", "!=", "cancel")], limit=1)
        )

    def _his_enrol_next_cohort(self):
        """La prochaine session d'integration avec des places, apres l'arrivee
        (p.3 Δ2). Sans session : la Formation est prevenue, et le passage
        quotidien inscrit la recrue des qu'une session existe."""
        induction = self.env.ref("his_hr_lifecycle.event_type_induction")
        Reg = self.env["event.registration"].sudo()
        for hiring in self.sudo().filtered("employee_id"):
            if hiring._his_registration():
                continue
            # Une inscription annulee est une objection de la Responsable RH (p.3 Δ5) :
            # pas de reinscription automatique, la Formation choisit a la main.
            if Reg.search_count([("his_hiring_id", "=", hiring.id), ("state", "=", "cancel")]):
                hiring._his_task_for(hiring.company_id._his_hr_user("training"), "_his_summary_cancelled_cohort")
                continue
            events = (
                self.env["event.event"]
                .sudo()
                .search(
                    [
                        ("event_type_id", "=", induction.id),
                        ("date_begin", ">=", fields.Datetime.to_datetime(hiring.start_date)),
                        ("company_id", "in", [False, hiring.company_id.id]),
                        ("stage_id.pipe_end", "=", False),
                    ],
                    order="date_begin",
                )
            )
            event = next((e for e in events if not e.seats_limited or e.seats_available > 0), None)
            if not event:
                hiring._his_task_for(hiring.company_id._his_hr_user("training"), "_his_summary_no_cohort")
                continue
            emp = hiring.employee_id
            # import_file : le mail « apres inscription » part par le cron d'Event
            # au lieu d'etre execute ici. Execute ici, il commite au milieu de la
            # transaction (hors test) et casse le savepoint de la signature :
            # la page de signature tombait en erreur (recette 2026-11-30).
            Reg.with_context(import_file=True).create(
                {
                    "event_id": event.id,
                    "partner_id": emp.work_contact_id.id,
                    "name": emp.name,
                    "email": hiring.private_email,
                    "his_hiring_id": hiring.id,
                    "his_employee_id": emp.id,
                }
            )
            hiring._his_close_task("_his_summary_no_cohort")

    @api.model
    def _cron_induction(self, today=None):
        """Chaque jour : inscrire les recrues restees sans session, envoyer la
        liste a la Responsable RH (elle peut objecter), puis a J-7 les
        invitations et l'annonce aux equipes. Chaque envoi une seule fois."""
        today = today or fields.Date.today()
        hirings = self.sudo().search([("state", "in", ("signed", "done")), ("employee_id", "!=", False)])
        for hiring in hirings.filtered(lambda h: not h._his_registration()):
            try:
                with self.env.cr.savepoint():
                    hiring._his_enrol_next_cohort()
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Hiring %s: induction enrolment failed", hiring.id)
        induction = self.env.ref("his_hr_lifecycle.event_type_induction")
        list_days = self._his_param("cohort_list_days", 10)
        objection_days = self._his_param("cohort_objection_days", 5)
        welcome_days = self._his_param("cohort_welcome_days", 7)
        events = (
            self.env["event.event"]
            .sudo()
            .search(
                [
                    ("event_type_id", "=", induction.id),
                    ("date_begin", ">=", fields.Datetime.to_datetime(today)),
                ]
            )
        )
        for event in events:
            try:
                with self.env.cr.savepoint():
                    days_left = (event.date_begin.date() - today).days
                    participants = event._his_participants()
                    to_list = participants.filtered(lambda r: not r.his_listed)
                    if to_list and days_left <= list_days:
                        self._his_send_cohort_list(event, to_list, objection_days)
                    to_announce = participants.filtered(lambda r: not r.his_announced)
                    if to_announce and days_left <= welcome_days:
                        self._his_invite_cohort(event, participants, to_announce)
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Induction %s: daily step failed", event.id)

    @api.model
    def _his_send_cohort_list(self, event, participants, objection_days):
        deadline = event.date_begin.date() - timedelta(days=objection_days)
        head = (event.company_id or self.env.company)._his_hr_user("head")
        env = head._his_lang_env()
        names = Markup("").join(
            Markup("<li>%s - %s</li>") % (reg.his_employee_id.name, reg.his_employee_id.job_id.name or "")
            for reg in participants
        )
        event.activity_schedule(
            "mail.mail_activity_data_todo",
            date_deadline=deadline,
            summary=env._("Induction participants: object before %s", fields.Date.to_string(deadline)),
            note=Markup("<p>%s</p><ul>%s</ul>")
            % (env._("To remove someone, cancel their registration before the deadline."), names),
            user_id=head.id,
        )
        participants.his_listed = True

    @api.model
    def _his_invite_cohort(self, event, participants, new):
        """Invitations aux responsables et intervenants (accepter ou refuser,
        nativement dans Agenda) ; la responsable d'une inscription tardive est
        ajoutee a l'invitation existante. Puis l'annonce aux equipes, des seuls
        nouveaux, avec leur photo."""
        managers = participants.his_employee_id.parent_id.user_id.filtered("active").partner_id
        attendees = managers | event.his_speaker_ids
        meeting = event.his_calendar_event_id
        if not meeting and attendees:
            event.his_calendar_event_id = (
                self.env["calendar.event"]
                .sudo()
                .create(
                    {
                        "name": event.name,
                        "start": event.date_begin,
                        "stop": event.date_end,
                        "location": event.address_id.display_name or False,
                        "partner_ids": [(6, 0, attendees.ids)],
                        "description": _("Induction session: please welcome the newcomers."),
                    }
                )
            )
        elif attendees - meeting.partner_ids:
            meeting.sudo().partner_ids = [(4, partner.id) for partner in attendees - meeting.partner_ids]
        channel = (event.company_id or self.env.company).his_hr_announcement_channel_id
        if channel:
            attachments = self.env["ir.attachment"].sudo()
            for emp in new.his_employee_id.filtered("image_1920"):
                attachments |= attachments.create(
                    {
                        "name": "%s.png" % emp.name,
                        "datas": emp.image_1920,
                        "res_model": "discuss.channel",
                        "res_id": channel.id,
                    }
                )
            lines = Markup("").join(
                Markup("<li><b>%s</b> - %s</li>") % (emp.name, emp.job_id.name or "") for emp in new.his_employee_id
            )
            channel.sudo().message_post(
                body=Markup("<p>%s</p><ul>%s</ul>") % (_("Please welcome our newcomers:"), lines),
                attachment_ids=attachments.ids,
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )
        new.his_announced = True

    def action_open_contract(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.acknowledgement",
            "res_id": self.contract_ack_id.id,
            "view_mode": "form",
        }

    def action_open_employee(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "hr.employee",
            "res_id": self.employee_id.id,
            "view_mode": "form",
        }

    # --- Premier jour : remise du materiel (p.2 Δ13) ---------------------------

    def action_hand_over(self):
        if not (
            self.env.su
            or self.env.user.has_group("his_hr_dossier.group_hr_admin")
            or self.env.user.has_group("his_hr_dossier.group_hr_it")
        ):
            raise AccessError(_("Only HR Administration or IT hands over assets."))
        today = fields.Date.today()
        for hiring in self.sudo():
            if hiring.state != "signed" or not hiring.employee_id:
                raise UserError(_("Assets are handed over once the contract is signed and the employee exists."))
            lines = hiring.asset_line_ids.filtered(lambda line: not line.handed_on)
            if not lines:
                raise UserError(_("List the assets handed over first."))
            for line in lines.filtered("lot_id"):
                holder = line.lot_id.his_holder_employee_id
                if holder and holder != hiring.employee_id and holder.active:
                    raise UserError(
                        _("%(lot)s is still held by %(holder)s.", lot=line.lot_id.display_name, holder=holder.name)
                    )
            lines.lot_id.his_holder_employee_id = hiring.employee_id
            lines.handed_on = today
            ack = self.env["his.hr.acknowledgement"]._his_request(
                hiring,
                _("Asset Handover - %s", hiring.name),
                "his_hr_lifecycle.report_asset_handover",
                hiring.employee_id,
            )
            lines.ack_id = ack
            hiring.handover_ack_id = ack

    # --- Suivis a 1, 3 et 6 mois (W2-10 Δ6) ------------------------------------

    @api.model
    def _his_followup_months(self):
        raw = self.env["ir.config_parameter"].sudo().get_param("his_hr.followup_months", "1,3,6") or ""
        return sorted({int(m) for m in raw.split(",") if m.strip().isdigit()})

    @api.model
    def _cron_followups(self, today=None):
        """Chaque suivi echu part une fois ; une arrivee deja ancienne recoit
        seulement ceux qui sont dus, chacun une fois."""
        today = today or fields.Date.today()
        months = self._his_followup_months()
        Follow = self.env["his.hr.followup"].sudo()
        for hiring in self.sudo().search([("state", "in", ("signed", "done")), ("employee_id", "!=", False)]):
            if not hiring.employee_id.active:
                continue
            done = {(f.months, f.respondent) for f in Follow.search([("hiring_id", "=", hiring.id)])}
            for month in months:
                if hiring.start_date + relativedelta(months=month) > today:
                    continue
                for respondent in ("recruit", "manager"):
                    if (month, respondent) in done:
                        continue
                    try:
                        with self.env.cr.savepoint():
                            hiring._his_send_followup(month, respondent, today)
                    except Exception:  # pylint: disable=broad-exception-caught
                        _logger.exception("Hiring %s: follow-up %s/%s failed", hiring.id, month, respondent)

    def _his_send_followup(self, month, respondent, today):
        self.ensure_one()
        emp = self.employee_id
        if respondent == "recruit":
            email = emp.private_email or emp.work_email
            if not email:
                # Rien n'est enregistre : le passage suivant reessaie.
                self.message_post(
                    body=_("No email for %(name)s: the %(months)s-month follow-up waits.", name=emp.name, months=month)
                )
                return
            survey = self.env.ref("his_hr_lifecycle.survey_followup_recruit").sudo()
            answer = survey._create_answer(email=email, check_attempts=False, lang_id=his_lang_id(self.env))
        else:
            user = self._his_manager_user()
            survey = self.env.ref("his_hr_lifecycle.survey_followup_manager").sudo()
            answer = survey._create_answer(user=user, check_attempts=False, lang_id=his_lang_id(self.env, user.lang))
        follow = (
            self.env["his.hr.followup"]
            .sudo()
            .create(
                {
                    "hiring_id": self.id,
                    "months": month,
                    "respondent": respondent,
                    "survey_input_id": answer.id,
                    "sent_on": today,
                }
            )
        )
        if respondent == "recruit":
            follow._his_mail_recruit(email)
        else:
            env = user._his_lang_env()
            self._his_task(
                user,
                env._("Answer the %(months)s-month follow-up of %(name)s", months=month, name=self.name),
                today,
                note=Markup("<a href='%s'>%s</a>") % (follow._his_link(), env._("Open the questionnaire")),
            )

    def action_open_followups(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Follow-ups"),
            "res_model": "his.hr.followup",
            "view_mode": "list,form",
            "domain": [("hiring_id", "=", self.id)],
        }
