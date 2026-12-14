import base64

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

from .his_acad_contract import NO_DATE, SEASONS_AR, his_acad_director
from .his_acad_mission import MISSION_KINDS, ROLES
from .his_acad_need import check_group
from .his_acad_sheet import MODES
from .his_person import TEACHER_TYPES

STATES = [
    ("generated", "Generated"),
    ("to_complete", "Supervisions to Complete"),
    ("checked", "Checked"),
    ("signing", "Being Signed"),
    ("signed", "Signed"),
    ("handed", "Handed Over"),
    ("cancelled", "Cancelled"),
]
# R8-2: the contracts that count, the same as the pay run's.
SIGNED_CONTRACT_STATES = ("signed", "copies", "notified", "handed")
EDITABLE = ("generated", "to_complete")
CANCELLABLE = ("generated", "to_complete", "checked", "signed")
# What a person may write outside the buttons (everything else goes through sudo).
ATTESTATION_WRITABLE = {"line_ids", "teaching_line_ids", "mission_line_ids", "manual_line_ids", "signed_scan"}
# Keeps a Latin year range in order inside an Arabic paragraph (LibreOffice prints 2027-2026 otherwise).
LTR_START, LTR_END = "\u2066", "\u2069"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def his_both(record, field, value):
    """The label of a selection value in French, then in Arabic ("Présentiel / حضوري"), read on
    the source model's field (its translations already exist)."""
    labels = [
        dict(record._fields[field]._description_selection(record.with_context(lang=lang).env)).get(value, "")
        for lang in (his_lang(record.env, "fr_FR"), his_lang(record.env, "ar_001"))
    ]
    return " / ".join(dict.fromkeys(filter(None, labels)))


def his_number(value):
    return f"{value or 0:g}".replace(".", ",")


class HisAcadAttestation(models.Model):
    """5.1: a teaching and supervision attestation for one teacher, academic year and company,
    generated from the signed contracts and the confirmed missions (R8-1..R8-7)."""

    _name = "his.acad.attestation"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teaching Attestation"
    _order = "id desc"
    _his_reason_methods = ("action_to_complete", "action_cancel")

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
    academic_year = fields.Char(required=True, readonly=True, help="Format YYYY-YYYY, e.g. 2026-2027.")
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    state = fields.Selection(STATES, default="generated", required=True, readonly=True, tracking=True)
    line_ids = fields.One2many("his.acad.attestation.line", "attestation_id", string="Rows")
    teaching_line_ids = fields.One2many(
        "his.acad.attestation.line", "attestation_id", string="Teaching", domain=[("kind", "=", "teaching")]
    )
    mission_line_ids = fields.One2many(
        "his.acad.attestation.line",
        "attestation_id",
        string="Supervision and Juries",
        domain=[("kind", "=", "mission")],
    )
    # The rows Faculty Affairs add (R8-5): the only ones the form lets them change.
    manual_line_ids = fields.One2many(
        "his.acad.attestation.line", "attestation_id", string="Added by Hand", domain=[("manual", "=", True)]
    )
    total_hours = fields.Float(compute="_compute_total_hours")
    batch_id = fields.Many2one("his.acad.batch", string="Signing Batch", readonly=True, index=True, copy=False)
    date_signed = fields.Date(string="Signed On", readonly=True, copy=False)
    pdf_id = fields.Many2one("ir.attachment", string="Attestation PDF", readonly=True, copy=False)
    docx_id = fields.Many2one("ir.attachment", string="Attestation (Word)", readonly=True, copy=False)
    # A year generated at once is rendered by the cron, not inside the request (review 8.2 I2).
    files_pending = fields.Boolean(string="Files Being Prepared", readonly=True, copy=False)
    signed_scan = fields.Binary(string="Signed Attestation (scan)", attachment=True, copy=False)
    handed_on = fields.Date(readonly=True, copy=False)
    document_id = fields.Many2one("his.hr.document", string="Copy in the File", readonly=True, copy=False)

    # HR-07 template fields (bilingual: French on the left, Arabic on the right).
    teacher_name_fr = fields.Char(compute="_compute_doc_labels")
    teacher_name_ar = fields.Char(compute="_compute_doc_labels")
    grade_label_fr = fields.Char(compute="_compute_doc_labels")
    grade_label_ar = fields.Char(compute="_compute_doc_labels")
    company_name_fr = fields.Char(compute="_compute_doc_labels")
    company_name_ar = fields.Char(compute="_compute_doc_labels")
    company_address_fr = fields.Char(compute="_compute_doc_labels")
    company_address_ar = fields.Char(compute="_compute_doc_labels")
    period_label_fr = fields.Char(compute="_compute_doc_labels")
    period_label_ar = fields.Char(compute="_compute_doc_labels")
    total_hours_label = fields.Char(compute="_compute_doc_labels")
    city_fr = fields.Char(compute="_compute_doc_labels")
    date_label = fields.Char(compute="_compute_doc_labels")
    signatory_fr = fields.Char(compute="_compute_doc_labels")
    signatory_ar = fields.Char(compute="_compute_doc_labels")

    _one_live_per_year = models.UniqueIndex("(person_id, academic_year, company_id) WHERE state != 'cancelled'")

    @api.depends("teaching_line_ids.hours")
    def _compute_total_hours(self):
        for attestation in self:
            attestation.total_hours = sum(attestation.teaching_line_ids.mapped("hours"))

    def _compute_doc_labels(self):
        for attestation in self:
            person = attestation.person_id.sudo()
            company = attestation.company_id.sudo()
            grade_fr, _sep, grade_ar = his_both(person, "rang_academique", person.rang_academique).partition(" / ")
            address = ", ".join(filter(None, (company.street, company.street2, company.city)))
            director = his_acad_director(self.env, company)
            year = attestation.academic_year or ""
            attestation.teacher_name_fr = person.name or ""
            attestation.teacher_name_ar = person.nom_arabe or person.name or ""
            attestation.grade_label_fr = grade_fr
            attestation.grade_label_ar = grade_ar or grade_fr
            attestation.company_name_fr = company.name or ""
            attestation.company_name_ar = company.his_name_ar or company.name or ""
            attestation.company_address_fr = address
            attestation.company_address_ar = company.his_address_ar or address
            attestation.period_label_fr = "l’année universitaire %s" % year
            attestation.period_label_ar = "الموسم الجامعي %s%s%s" % (LTR_START, year, LTR_END)
            attestation.total_hours_label = his_number(attestation.total_hours)
            attestation.city_fr = company.city or ""
            day = attestation.date_signed or fields.Date.context_today(attestation)
            attestation.date_label = day.strftime("%d/%m/%Y") if day else NO_DATE
            attestation.signatory_fr = director.name or ""
            attestation.signatory_ar = director.name or ""

    def _his_render_files(self):
        """R8-4 / 11: the attestation as PDF and Word, attached; the previous files go."""
        Report = self.env["ir.actions.report"]
        Attachment = self.env["ir.attachment"].sudo()
        for attestation in self:
            name = "attestation_%s_%s" % (attestation.teacher_name_fr, attestation.academic_year)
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
            attestation.sudo().write({"pdf_id": files[0].id, "docx_id": files[1].id, "files_pending": False})
        return True

    @api.model
    def _cron_his_render_files(self):
        """Renders the files of the attestations generated for a whole year, one commit each."""
        todo = self.sudo().search([("files_pending", "=", True), ("state", "in", EDITABLE)], limit=200)
        # Commits only inside the cron run (outside, _commit_progress commits the caller's cursor).
        in_cron = bool(self.env.context.get("cron_id"))
        Cron = self.env["ir.cron"]
        if in_cron:
            Cron._commit_progress(remaining=len(todo))
        for attestation in todo:
            attestation._his_render_files()
            if in_cron and not Cron._commit_progress(1):
                break

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("An attestation is generated by Odoo: use Generate Attestations."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].next_by_code("his.acad.attestation") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) - ATTESTATION_WRITABLE:
                raise AccessError(_("This step changes through its buttons only."))
            check_group(self.env, "hr")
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
    def _his_sources(self, person, year, company):
        """R8-2: the sheet lines of the signed contracts and the confirmed missions of the year."""
        lines = (
            self.env["his.acad.sheet.line"]
            .sudo()
            .search(
                [
                    ("contract_id.person_id", "=", person.id),
                    ("contract_id.state", "in", SIGNED_CONTRACT_STATES),
                    ("contract_id.company_id", "=", company.id),
                    ("contract_id.semester_id.academic_year", "=", year),
                ]
            )
        )
        missions = (
            self.env["his.acad.mission"]
            .sudo()
            .search(
                [
                    ("person_id", "=", person.id),
                    ("state", "=", "confirmed"),
                    ("company_id", "=", company.id),
                    ("semester_id.academic_year", "=", year),
                ]
            )
        )
        return lines, missions

    def _his_snapshot(self):
        """R8-3/R8-4: rebuilds the generated rows; Faculty Affairs' own rows stay."""
        Line = self.env["his.acad.attestation.line"].sudo()
        for attestation in self.sudo():
            lines, missions = self._his_sources(
                attestation.person_id, attestation.academic_year, attestation.company_id
            )
            # R8-3: the hours paid (due - deducted) once the pay table went to Finance, else planned.
            paid = {}
            for pay in (
                self.env["his.acad.pay.line"]
                .sudo()
                .search(
                    [
                        ("sheet_line_id", "in", lines.ids),
                        ("run_id.state", "=", "sent_finance"),
                        ("kind", "!=", "annex01"),  # content is paid as a whole: no hours on its pay line
                    ]
                )
            ):
                paid[pay.sheet_line_id.id] = paid.get(pay.sheet_line_id.id, 0) + max(
                    pay.hours_due - pay.hours_deducted, 0
                )
            attestation.line_ids.filtered(lambda r: not r.manual).unlink()
            Line.create(
                [
                    {
                        "attestation_id": attestation.id,
                        "kind": "teaching",
                        "sequence": 10,
                        "sheet_line_id": line.id,
                        "semester_id": line.contract_id.semester_id.id,
                        "module_id": line.module_id.id,
                        "group_id": line.group_id.id,
                        "mode": line.mode,
                        "hours": paid.get(line.id, attestation._his_planned_hours(line)),
                    }
                    for line in lines.sorted(
                        lambda li: (li.contract_id.semester_id.date_start, li.module_id.code or "")
                    )
                ]
                + [
                    {
                        "attestation_id": attestation.id,
                        "kind": "mission",
                        "sequence": 20,
                        "mission_id": mission.id,
                        "semester_id": mission.semester_id.id,
                        "mission_kind": mission.kind,
                        "role": mission.role,
                        "count": mission.count,
                    }
                    for mission in missions.sorted(lambda m: (m.semester_id.date_start, m.kind))
                ]
            )
            if not attestation.employee_id:
                attestation.employee_id = lines.contract_id.employee_id[:1] or self.env[
                    "hr.employee"
                ].sudo().with_context(active_test=False).search(
                    [("person_id", "=", attestation.person_id.id)], order="id", limit=1
                )
        return True

    @api.model
    def _his_planned_hours(self, line):
        # Flipped content is paid on the lecture hours only (spec 10), as the contract prints.
        return line.hours_lecture * line.weeks if line.rate_family == "flipped_content" else line.planned_hours

    def action_regenerate(self):
        check_group(self.env, "hr")
        self._his_check_state(*EDITABLE)
        self._his_snapshot()
        self.sudo().state = "generated"
        self._his_render_files()
        self._his_log("Attestation regenerated")
        return True

    def action_to_complete(self, reason=None):
        """5.1 (Δ2): supervisions or juries are missing; Faculty Affairs add them, then regenerate."""
        check_group(self.env, "hr")
        self._his_check_state("generated")
        self._his_log("Supervisions to complete", decision="on_hold", reason=reason)
        self.sudo().state = "to_complete"
        return True

    def action_check(self):
        check_group(self.env, "hr")
        self._his_check_state("generated")
        if self.filtered("files_pending"):
            raise UserError(_("The attestation file is still being prepared: check it in a few minutes."))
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

    def action_open_to_complete(self):
        return self._his_open_reason("action_to_complete", _("Supervisions to Complete"))

    def action_open_cancel(self):
        return self._his_open_reason("action_cancel", _("Cancel the Attestation"))


class HisAcadAttestationLine(models.Model):
    """A row of the attestation: a module taught or a supervision / jury mission (R8-4)."""

    _name = "his.acad.attestation.line"
    _description = "Attestation Row"
    _order = "attestation_id, sequence, id"

    attestation_id = fields.Many2one("his.acad.attestation", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=30)
    kind = fields.Selection([("teaching", "Teaching"), ("mission", "Mission")], required=True, default="mission")
    manual = fields.Boolean(string="Added by Hand", readonly=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester")
    module_id = fields.Many2one("his.academic.module", string="Module")
    group_id = fields.Many2one("his.academic.group", string="Student Group")
    mode = fields.Selection(MODES)
    hours = fields.Float()
    mission_kind = fields.Selection(MISSION_KINDS, string="Mission")
    role = fields.Selection(ROLES)
    count = fields.Integer(default=1)
    sheet_line_id = fields.Many2one("his.acad.sheet.line", string="Teaching Line", readonly=True)
    mission_id = fields.Many2one("his.acad.mission", string="Source Mission", readonly=True)
    # HR-07 row fields, French / Arabic.
    semester_label = fields.Char(compute="_compute_doc_labels")
    module_label = fields.Char(compute="_compute_doc_labels")
    group_label = fields.Char(compute="_compute_doc_labels")
    mode_label = fields.Char(compute="_compute_doc_labels")
    hours_label = fields.Char(compute="_compute_doc_labels")
    kind_label = fields.Char(compute="_compute_doc_labels")
    role_label = fields.Char(compute="_compute_doc_labels")
    count_label = fields.Char(compute="_compute_doc_labels")

    def _compute_doc_labels(self):
        for row in self:
            semester = row.semester_id.sudo()
            season = his_both(semester, "season", semester.season).split(" / ")[0] if semester else ""
            row.semester_label = " / ".join(filter(None, (season, SEASONS_AR.get(semester.season))))
            module = row.module_id.sudo()
            row.module_label = " – ".join(filter(None, (module.code, module.name)))
            row.group_label = row.group_id.sudo().name or ""
            line, mission = self.env["his.acad.sheet.line"], self.env["his.acad.mission"]
            row.mode_label = his_both(line, "mode", row.mode) if row.mode else ""
            row.hours_label = his_number(row.hours)
            row.kind_label = his_both(mission, "kind", row.mission_kind) if row.mission_kind else ""
            row.role_label = his_both(mission, "role", row.role) if row.role else ""
            row.count_label = str(row.count or "")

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
                vals.update(manual=True, sheet_line_id=False, mission_id=False)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            self._his_check_editable(self.attestation_id)
            if self.filtered(lambda r: not r.manual):
                raise UserError(_("A generated row comes from the contracts and missions: regenerate instead."))
            if {"attestation_id", "manual", "sheet_line_id", "mission_id"} & set(vals):
                raise AccessError(_("This step changes through its buttons only."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_his_manual_only(self):
        if not self.env.su:
            self._his_check_editable(self.attestation_id)
            if self.filtered(lambda r: not r.manual):
                raise UserError(_("A generated row comes from the contracts and missions: regenerate instead."))
