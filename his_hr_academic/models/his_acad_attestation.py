import base64

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError, ValidationError

from .his_acad_contract import NO_DATE, his_acad_director
from .his_acad_need import check_group
from .his_acad_pay import PAID_LINE_DOMAIN
from .his_person import TEACHER_TYPES

STATES = [
    ("generated", "Generated"),
    ("checked", "Checked"),
    ("signing", "Being Signed"),
    ("signed", "Signed"),
    ("handed", "Handed Over"),
    ("cancelled", "Cancelled"),
]
# R8-2: the contracts that count, the same as the pay run's.
SIGNED_CONTRACT_STATES = ("signed", "copies", "notified", "handed")
EDITABLE = ("generated",)
CANCELLABLE = ("generated", "checked", "signed")
# A handed or cancelled attestation is history; the next request makes a new one.
CLOSED = ("handed", "cancelled")
# What a person may write outside the buttons (everything else goes through sudo).
ATTESTATION_WRITABLE = {"line_ids", "manual_line_ids", "birth_date", "signed_scan"}
# HR-07 level column: "السنة 1 ليسانس (specialty)".
LEVEL_AR = {
    "L1": ("1", "ليسانس"),
    "L2": ("2", "ليسانس"),
    "L3": ("3", "ليسانس"),
    "M1": ("1", "ماستر"),
    "M2": ("2", "ماستر"),
}
# Keeps a Latin year range in order inside an Arabic paragraph (LibreOffice prints 2027-2026 otherwise).
LTR_START, LTR_END = "\u2066", "\u2069"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def his_ar_label(record, field, value):
    """The Arabic label of a selection value, read on the source model's field (its
    translations already exist); the English one when Arabic is not installed."""
    env = record.with_context(lang=his_lang(record.env, "ar_001")).env
    return dict(record._fields[field]._description_selection(env)).get(value, "")


def his_ltr(text):
    return f"{LTR_START}{text}{LTR_END}" if text else ""


class HisAcadAttestation(models.Model):
    """5.1: the teaching attestation HR-07, issued on request for one teacher and company:
    every module taught at the institute, years Odoo knows plus past years added by hand."""

    _name = "his.acad.attestation"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teaching Attestation"
    _order = "id desc"
    _his_reason_methods = ("action_cancel",)

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    person_id = fields.Many2one(
        "his.person",
        string="Teacher",
        required=True,
        readonly=True,
        index=True,
        ondelete="restrict",
        domain=[("type_personne", "in", TEACHER_TYPES)],
    )
    # Faculty Affairs have no read on persons: the search bar searches this copy.
    teacher_name = fields.Char(related="person_id.name", store=True, string="Teacher Name")
    employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True, index=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    state = fields.Selection(STATES, default="generated", required=True, readonly=True, tracking=True)
    # Printed on HR-07; filled from the employee, typed by Faculty Affairs when missing.
    birth_date = fields.Date(string="Date of Birth")
    line_ids = fields.One2many("his.acad.attestation.line", "attestation_id", string="Modules")
    # The rows Faculty Affairs add (R8-5): the only ones the form lets them change.
    manual_line_ids = fields.One2many(
        "his.acad.attestation.line", "attestation_id", string="Added by Hand", domain=[("manual", "=", True)]
    )
    batch_id = fields.Many2one("his.acad.batch", string="Signing Batch", readonly=True, index=True, copy=False)
    date_signed = fields.Date(string="Signed On", readonly=True, copy=False)
    pdf_id = fields.Many2one("ir.attachment", string="Attestation PDF", readonly=True, copy=False)
    docx_id = fields.Many2one("ir.attachment", string="Attestation (Word)", readonly=True, copy=False)
    signed_scan = fields.Binary(string="Signed Attestation (scan)", attachment=True, copy=False)
    handed_on = fields.Date(readonly=True, copy=False)
    document_id = fields.Many2one("his.hr.document", string="Copy in the File", readonly=True, copy=False)

    # HR-07 template fields (Arabic).
    teacher_name_ar = fields.Char(compute="_compute_doc_labels")
    grade_label_ar = fields.Char(compute="_compute_doc_labels")
    birth_date_label = fields.Char(compute="_compute_doc_labels")
    company_name_ar = fields.Char(compute="_compute_doc_labels")
    date_label = fields.Char(compute="_compute_doc_labels")
    signatory_ar = fields.Char(compute="_compute_doc_labels")

    _one_live = models.UniqueIndex("(person_id, company_id) WHERE state NOT IN ('handed', 'cancelled')")

    def _compute_doc_labels(self):
        for attestation in self:
            person = attestation.person_id.sudo()
            company = attestation.company_id.sudo()
            attestation.teacher_name_ar = person.nom_arabe or person.name or ""
            attestation.grade_label_ar = his_ar_label(person, "rang_academique", person.rang_academique)
            born = attestation.birth_date
            attestation.birth_date_label = born.strftime("%d/%m/%Y") if born else NO_DATE
            attestation.company_name_ar = company.his_name_ar or company.name or ""
            day = attestation.date_signed or fields.Date.context_today(attestation)
            attestation.date_label = day.strftime("%d/%m/%Y") if day else NO_DATE
            attestation.signatory_ar = his_acad_director(self.env, company).name or ""

    def _his_render_files(self):
        """R8-4 / 11: the attestation as PDF and Word, attached; the previous files go."""
        Report = self.env["ir.actions.report"]
        Attachment = self.env["ir.attachment"].sudo()
        # Rows just added sit at the end of the cache: the paper reads them in their print order.
        self.invalidate_recordset(["line_ids"])
        for attestation in self:
            name = "attestation_%s_%s" % (attestation.teacher_name, (attestation.name or "").replace("/", "-"))
            # Only the files generated before: never a file posted in the chatter (review 8.2 I1).
            (attestation.sudo().pdf_id | attestation.sudo().docx_id).unlink()
            pdf, _filetype = Report._render_py3o("his_hr_academic.report_acad_attestation", attestation.ids)
            docx = Report._his_render_py3o_as("his_hr_academic.report_acad_attestation", attestation.ids, "docx")
            files = Attachment.create(
                [
                    {
                        "name": f"{name}.{ext}",
                        "datas": base64.b64encode(data),
                        "res_model": attestation._name,
                        "res_id": attestation.id,
                        "mimetype": mimetype,
                    }
                    for data, ext, mimetype in ((pdf, "pdf", "application/pdf"), (docx, "docx", DOCX))
                ]
            )
            attestation.sudo().write({"pdf_id": files[0].id, "docx_id": files[1].id})
        return True

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("An attestation is generated by Odoo: use Generate an Attestation."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].next_by_code("his.acad.attestation") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) - ATTESTATION_WRITABLE:
                raise AccessError(_("This step changes through its buttons only."))
            check_group(self.env, "hr")
            if "birth_date" in vals:
                self._his_check_state(*EDITABLE)
            if "signed_scan" in vals:
                # The scan of the paper signed by the director, once and only before the handover.
                self._his_check_state("signed")
        return super().write(vals)

    def _his_log(self, step, decision="done", reason=False):
        return self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_check_state(self, *states):
        if self.filtered(lambda a: a.state not in states):
            raise UserError(_("This step does not apply to an attestation in this state."))

    # --- 5.1 generation ------------------------------------------------------------------

    @api.model
    def _his_sources(self, person, company):
        """The sheet lines of the teacher's signed contracts at the company, in semesters that
        have ended (a request in October does not attest the running semester)."""
        return (
            self.env["his.acad.sheet.line"]
            .sudo()
            .search(
                [
                    ("contract_id.person_id", "=", person.id),
                    ("contract_id.state", "in", SIGNED_CONTRACT_STATES),
                    ("contract_id.company_id", "=", company.id),
                    ("contract_id.semester_id.date_end", "<", fields.Date.context_today(self)),
                    *PAID_LINE_DOMAIN,
                ]
            )
        )

    def _his_snapshot(self):
        """Rebuilds the generated rows, one per module, level, specialty and academic year;
        Faculty Affairs' own rows stay."""
        Line = self.env["his.acad.attestation.line"].sudo()
        for attestation in self.sudo():
            lines = self._his_sources(attestation.person_id, attestation.company_id)
            attestation.line_ids.filtered(lambda r: not r.manual).unlink()
            rows, seen = [], set()
            for line in lines.sorted(
                lambda li: (li.contract_id.semester_id.date_start, li.module_id.code or "", li.id)
            ):
                semester = line.contract_id.semester_id
                level, specialty = Line._his_level_of(line.group_id, line.module_id)
                key = (line.module_id.id, level, specialty.id, semester.academic_year)
                if key in seen:
                    continue
                seen.add(key)
                rows.append(
                    {
                        "attestation_id": attestation.id,
                        "sequence": 10,
                        "sheet_line_id": line.id,
                        "semester_id": semester.id,
                        "module_id": line.module_id.id,
                        "group_id": line.group_id.id,
                    }
                )
            Line.create(rows)
            if not attestation.employee_id:
                attestation.employee_id = lines.contract_id.employee_id[:1] or self.env[
                    "hr.employee"
                ].sudo().with_context(active_test=False).search(
                    [("person_id", "=", attestation.person_id.id)], order="id", limit=1
                )
            if not attestation.birth_date and attestation.employee_id.birthday:
                attestation.birth_date = attestation.employee_id.birthday
        return True

    def action_regenerate(self):
        check_group(self.env, "hr")
        self._his_check_state(*EDITABLE)
        self._his_snapshot()
        self._his_render_files()
        self._his_log("Attestation regenerated")
        return True

    def action_check(self):
        check_group(self.env, "hr")
        self._his_check_state("generated")
        for attestation in self:
            if not attestation.line_ids:
                raise UserError(_("Add at least one row (module, level, year) before checking the attestation."))
            blank = attestation.line_ids.filtered(lambda r: not r.level_label or not r.year_label)
            if blank.filtered("manual"):
                raise UserError(_("Every row needs a level and an academic year: complete the rows added by hand."))
            if blank:
                raise UserError(
                    _(
                        "%(modules)s has no level: set it on the module (Academic HR catalogue), then regenerate.",
                        modules=", ".join(blank.module_id.mapped("name")),
                    )
                )
            if not attestation.birth_date:
                raise UserError(_("Type the teacher's date of birth before checking the attestation."))
            if not attestation.person_id.sudo().nom_arabe:
                raise UserError(
                    _("The teacher has no Arabic name: ask HR to fill it in the teacher's record, then check again.")
                )
        # The paper the director signs carries the rows as checked, hand rows included (final review I1).
        self._his_render_files()
        self.sudo().state = "checked"
        self._his_log("Attestation checked")
        return True

    def action_cancel(self, reason=None):
        check_group(self.env, "hr")
        self._his_check_state(*CANCELLABLE)
        self._his_log("Attestation cancelled", decision="rejected", reason=reason)
        self.sudo().write({"state": "cancelled", "batch_id": False})
        return True

    # --- 5.1 signature and handover ----------------------------------------------------

    def action_add_to_batch(self):
        """R8-8: checked attestations go into the open draft batch of attestations (or a new one)."""
        check_group(self.env, "hr")
        self._his_check_state("checked")
        Batch = self.env["his.acad.batch"]
        batch = Batch.search([("kind", "=", "attestations"), ("state", "=", "draft")], order="id desc", limit=1)
        batch = batch or Batch.create({"kind": "attestations"})
        self.sudo().batch_id = batch
        self._his_log("Added to the signing batch", reason=batch.name)
        return {"type": "ir.actions.act_window", "res_model": "his.acad.batch", "res_id": batch.id, "view_mode": "form"}

    def action_handed(self):
        """5.1 (Δ4, R8-7): handed over; the signed scan is filed and offered in the teacher's space."""
        check_group(self.env, "hr")
        self._his_check_state("signed")
        doc_type = self.env.ref("his_hr_academic.doc_type_acad_attestation")
        template = self.env.ref("his_hr_academic.mail_template_acad_attestation_handed").sudo()
        for attestation in self:
            if not attestation.signed_scan:
                raise UserError(_("Attach the scan of the signed attestation first."))
            vals = {"state": "handed", "handed_on": fields.Date.today()}
            if attestation.employee_id:
                vals["document_id"] = (
                    self.env["his.hr.document"]
                    .sudo()
                    .create(
                        {
                            "employee_id": attestation.employee_id.id,
                            "type_id": doc_type.id,
                            "file": attestation.signed_scan,
                            "file_name": f"{attestation.name.replace('/', '-')}.pdf",
                            "state": "accepted",
                        }
                    )
                    .id
                )
            attestation.sudo().write(vals)
            attestation._his_open_portal()
            template.with_context(lang=attestation._his_teacher_lang()).send_mail(attestation.id)
            attestation._his_log("Attestation handed over")
        return True

    def _his_teacher_lang(self):
        return his_lang(self.env, self.person_id.sudo().partner_id.lang)

    def _his_open_portal(self):
        """The teacher's login (re)opened like for a contract (R5-14); a staff member whose
        internal login is archived gets the paper only (logged, never blocking the handover)."""
        contract = (
            self.env["his.acad.contract"]
            .sudo()
            .search([("person_id", "=", self.person_id.id)], order="id desc", limit=1)
        )
        if not contract:
            return
        try:
            with self.env.cr.savepoint():
                contract._his_portal_user()
        except UserError as exc:
            self.sudo().message_post(body=str(exc))

    def action_open_cancel(self):
        return self._his_open_reason("action_cancel", _("Cancel the Attestation"))


class HisAcadAttestationLine(models.Model):
    """A row of HR-07: a module taught, its level and specialty, and the academic year. Rows
    added by hand pick from the catalogue or, for years before Odoo, give plain text."""

    _name = "his.acad.attestation.line"
    _description = "Attestation Row"
    _order = "attestation_id, sequence, id"

    attestation_id = fields.Many2one("his.acad.attestation", required=True, ondelete="cascade", index=True)
    # Hand rows (default 5) are for the years before Odoo: they print before the generated rows (10).
    sequence = fields.Integer(default=5)
    manual = fields.Boolean(string="Added by Hand", readonly=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester")
    module_id = fields.Many2one("his.academic.module", string="Module")
    group_id = fields.Many2one("his.academic.group", string="Student Group")
    sheet_line_id = fields.Many2one("his.acad.sheet.line", string="Teaching Line", readonly=True)
    # Past years Odoo does not know (decided 2026-12-14): plain text wins when set.
    text_module = fields.Char(string="Module (text)")
    text_level = fields.Char(string="Level (text)", help="As printed, e.g. السنة 1 ليسانس (التخصص).")
    text_year = fields.Char(string="Academic Year (text)", help="e.g. 2019-2020.")
    module_label = fields.Char(compute="_compute_doc_labels")
    level_label = fields.Char(compute="_compute_doc_labels")
    year_label = fields.Char(compute="_compute_doc_labels")

    @api.model
    def _his_level_of(self, group, module):
        """Level and specialty: the group's, else the module's (FLP lines often have no group)."""
        group, module = group.sudo(), module.sudo()
        return group.level or module.level or False, group.specialty_id or module.specialty_id

    @api.depends("text_module", "text_level", "text_year", "module_id", "group_id", "semester_id")
    def _compute_doc_labels(self):
        for row in self:
            row.module_label = row.text_module or row.module_id.sudo().name or ""
            level, specialty = self._his_level_of(row.group_id, row.module_id)
            computed = ""
            if level in LEVEL_AR:
                number, degree = LEVEL_AR[level]
                computed = "السنة %s %s" % (number, degree)
                if specialty.name:
                    # First-strong isolate: a French name keeps its brackets in the Arabic line.
                    computed += " (\u2068%s\u2069)" % specialty.name
            row.level_label = row.text_level or computed
            row.year_label = his_ltr(row.text_year or row.semester_id.sudo().academic_year or "")

    @api.constrains("attestation_id", "module_id", "text_module", "semester_id", "text_year")
    def _check_his_module(self):
        if self.filtered(lambda r: not r.module_id and not (r.text_module or "").strip()):
            raise ValidationError(_("A row needs a module: pick one or type it."))
        if self.filtered(lambda r: not r.semester_id and not (r.text_year or "").strip()):
            raise ValidationError(_("A row needs an academic year: pick the semester or type the year."))

    def _his_check_editable(self, attestations):
        check_group(self.env, "hr")
        if attestations.filtered(lambda a: a.state not in EDITABLE):
            raise UserError(_("The rows change only before the attestation is checked."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            self._his_check_editable(
                self.env["his.acad.attestation"].browse([vals.get("attestation_id") for vals in vals_list])
            )
            for vals in vals_list:
                vals.update(manual=True, sheet_line_id=False)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            self._his_check_editable(self.attestation_id)
            if self.filtered(lambda r: not r.manual):
                raise UserError(_("A generated row comes from the contracts: regenerate instead."))
            if {"attestation_id", "manual", "sheet_line_id"} & set(vals):
                raise AccessError(_("This step changes through its buttons only."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_his_manual_only(self):
        if not self.env.su:
            self._his_check_editable(self.attestation_id)
            if self.filtered(lambda r: not r.manual):
                raise UserError(_("A generated row comes from the contracts: regenerate instead."))
