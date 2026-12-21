from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, UserError, ValidationError

GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
OPEN = ("requested", "ready")


class HisHrWorkAttestation(models.Model):
    """P3 (spec 4): proof of employment on request. The employee (or HR for them) asks, HR Administration generates
    the attestation (D5) in one click, the signed paper is handed over."""

    _name = "his.hr.work.attestation"
    _description = "Work Attestation"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.hr.doc.mixin"]
    _order = "id desc"

    employee_id = fields.Many2one(
        "hr.employee",
        required=True,
        index=True,
        readonly=True,
        default=lambda self: self.env.user.employee_id,
        tracking=True,
    )
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    purpose = fields.Char(help="Optional: what the attestation is for (bank, visa, administration).")
    copies = fields.Integer(default=1, required=True)
    state = fields.Selection(
        [
            ("requested", "Requested"),
            ("ready", "Ready to Collect"),
            ("handed", "Handed Over"),
            ("cancelled", "Cancelled"),
        ],
        default="requested",
        required=True,
        readonly=True,
        tracking=True,
        index=True,
    )
    requested_by_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    date_generated = fields.Date(string="Generated On", readonly=True, copy=False)
    his_doc_ref = fields.Char(string="Reference", readonly=True, copy=False)
    document_id = fields.Many2one("his.hr.document", string="Attestation in the File", readonly=True, copy=False)
    his_is_hr = fields.Boolean(compute="_compute_his_is_hr")

    # D5 fields (French).
    his_doc_ref_label = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_employee = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_birth_date = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_birth_place = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_ssnid = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_home = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_start_date = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_job = fields.Char(compute="_compute_his_doc_attestation")
    his_doc_date = fields.Char(compute="_compute_his_doc_attestation")

    @api.constrains("copies")
    def _check_his_copies(self):
        if self.filtered(lambda a: not 1 <= a.copies <= 5):
            raise ValidationError(_("From 1 to 5 copies."))

    @api.depends("employee_id")
    def _compute_display_name(self):
        for attestation in self:
            attestation.display_name = his_title(
                attestation, self.env._("Work Attestation"), attestation.employee_id, attestation.his_doc_ref
            )

    @api.depends_context("uid")
    def _compute_his_is_hr(self):
        self.his_is_hr = self.env.user.has_group(GROUP_ADMIN)

    def _his_doc_data(self):
        """What D5 prints, read in sudo from the employee file (only HR Administration generates)."""
        employee = self.sudo().employee_id.with_context(lang=his_lang(self.env, "fr_FR"))
        version = employee.version_id
        address = ", ".join(filter(None, (version.private_street, version.private_street2, version.private_city)))
        starts = employee.version_ids.filtered("contract_date_start").mapped("contract_date_start")
        return {
            "birth_date": employee.birthday,
            "birth_place": employee.place_of_birth,
            "ssnid": version.ssnid,
            "home": address,
            "start_date": min(starts) if starts else False,
            "job": employee.job_id.name or employee.job_title,
        }

    def _his_missing(self):
        labels = {
            "birth_date": _("date of birth"),
            "birth_place": _("place of birth"),
            "ssnid": _("social security number"),
            "home": _("private address"),
            "start_date": _("start date of the first contract"),
            "job": _("job"),
        }
        data = self._his_doc_data()
        return [label for key, label in labels.items() if not data[key]]

    def _compute_his_doc_attestation(self):
        for attestation in self:
            data = attestation._his_doc_data()
            attestation.his_doc_ref_label = attestation.sudo().his_doc_ref or ""
            attestation.his_doc_employee = attestation.sudo().employee_id.name or ""
            attestation.his_doc_birth_date = self._his_doc_day(data["birth_date"])
            attestation.his_doc_birth_place = data["birth_place"] or ""
            attestation.his_doc_ssnid = data["ssnid"] or ""
            attestation.his_doc_home = data["home"]
            attestation.his_doc_start_date = self._his_doc_day(data["start_date"])
            attestation.his_doc_job = data["job"] or ""
            attestation.his_doc_date = self._his_doc_day(attestation.date_generated)

    # --- Request ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for key in ("state", "his_doc_ref", "document_id", "date_generated"):
                vals.pop(key, None)
            vals["requested_by_id"] = self.env.uid
        attestations = super().create(vals_list)
        is_hr = self.env.su or self.env.user.has_group(GROUP_ADMIN)
        for attestation in attestations.sudo():
            employee = attestation.employee_id
            if not is_hr and employee.user_id != self.env.user:
                raise AccessError(_("You request a work attestation for yourself only."))
            if employee.his_is_vacataire:
                raise ValidationError(
                    _("Hourly teachers get the teaching attestation of Faculty Affairs, not a work attestation.")
                )
            if self.search_count(
                [("employee_id", "=", employee.id), ("state", "in", OPEN), ("id", "!=", attestation.id)]
            ):
                raise ValidationError(_("A work attestation of %s is already requested or ready.", employee.name))
            admin = (employee.company_id or self.env.company)._his_hr_user("admin")
            attestation.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=admin.id,
                summary=admin._his_lang_env()._("Work attestation of %s: generate it", employee.name),
            )
        return attestations

    def write(self, vals):
        if not self.env.su and not self.env.user.has_group(GROUP_ADMIN):
            raise AccessError(_("Use the buttons."))
        if not self.env.su and {"state", "his_doc_ref", "document_id", "date_generated", "employee_id"} & vals.keys():
            raise AccessError(_("Use the buttons."))
        return super().write(vals)

    # --- Buttons ------------------------------------------------------------------

    def _his_check_hr(self):
        if self.env.su:
            return
        if not self.env.user.has_group(GROUP_ADMIN):
            raise AccessError(_("HR Administration handles work attestations."))
        if self.filtered(lambda a: a.sudo().employee_id.user_id == self.env.user):
            raise AccessError(_("Another person of HR handles your own work attestation."))

    def action_his_generate(self):
        """Numbered on the generation day in the employee's company register, printed as the system and filed
        (restricted, visible to the employee). Missing data blocks it with the list."""
        self._his_check_hr()
        if self.filtered(lambda a: a.state != "requested"):
            raise UserError(_("Only a requested attestation is generated."))
        for attestation in self:
            missing = attestation._his_missing()
            if missing:
                raise UserError(
                    _(
                        "Complete the file of %(employee)s first: %(missing)s.",
                        employee=attestation.sudo().employee_id.name,
                        missing=", ".join(missing),
                    )
                )
        doc_type = self.env.ref("his_hr_documents.doc_type_work_attestation")
        today = fields.Date.context_today(self)
        for attestation in self.sudo():
            employee = attestation.employee_id
            company = employee.company_id or self.env.company
            attestation.write(
                {"date_generated": today, "his_doc_ref": company.with_company(company)._his_doc_next_ref(today)}
            )
            name = "%s - %s - %s" % (
                self.env._("Work attestation"),
                employee.name,
                attestation.his_doc_ref.removeprefix("N° ").replace("/", "-"),
            )
            attestation.write(
                {
                    "state": "ready",
                    "document_id": attestation._his_doc_store(
                        "his_hr_documents.report_work_attestation", doc_type, name
                    ).id,
                }
            )
            attestation.activity_ids.unlink()
            attestation.message_post(
                body=_("Your work attestation is ready: collect the signed copy at the HR office."),
                partner_ids=employee.user_id.partner_id.ids,
                subtype_xmlid="mail.mt_note",
            )
        return True

    def action_his_handed(self):
        self._his_check_hr()
        if self.filtered(lambda a: a.state != "ready"):
            raise UserError(_("Only an attestation ready to collect is handed over."))
        self.sudo().state = "handed"

    def action_his_cancel(self):
        """The employee while it is requested, HR Administration until it is handed over."""
        for attestation in self:
            if attestation.state not in OPEN:
                raise UserError(_("This attestation is closed."))
            own = attestation.sudo().employee_id.user_id == self.env.user
            hr = self.env.su or self.env.user.has_group(GROUP_ADMIN)
            if not hr and (not own or attestation.state != "requested"):
                raise AccessError(_("You cancel your own request while it is requested only."))
        self.sudo().write({"state": "cancelled"})
        self.sudo().activity_ids.unlink()
