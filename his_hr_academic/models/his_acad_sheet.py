import base64

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError, ValidationError

from .his_acad_import import _faculty_affairs_user

SOURCES = [
    ("classroom_recruitment", "Classroom Recruitment"),
    ("flp", "FLP Sheet"),
    ("renewal", "Renewal"),
    ("speakers", "Speakers"),
]
MODES = [
    ("classroom", "Classroom"),
    ("enhanced", "Enhanced"),
    ("live", "Live"),
    ("flipped", "Flipped"),
    ("digital", "Digital"),
]
IN_PRESENCE = ("classroom", "enhanced", "live")
FOLLOW_UP = 0.3  # Flipped content: 30 % follow-up on top of the content fees (spec 10)
# Faculty Affairs set the rate until the contract is generated (R5-3).
RATE_FIELDS = {"rate_domain", "hourly_rate"}
# Pay figures: Faculty Affairs and the director only (final review I2; R5-20).
PAY_GROUPS = "his_hr_academic.group_acad_hr,his_hr_academic.group_acad_director"
# Set by Odoo only (contract creation, FLP import).
LINE_PROTECTED = {
    "contract_id",
    "flp_key",
    "flp_course_ids",
    "flp_annex",
    "flp_done",
    "att_progress",
    "att_absences",
    "att_import_id",
}
# Changes only through the buttons (sudo).
SHEET_PROTECTED = {"state", "name", "person_id", "applicant_id", "need_id", "source"}


def check_sheet_actor(env):
    """Faculty Affairs or a programme head (1.7)."""
    user = env.user
    if not (env.su or any(user.has_group(f"his_hr_academic.group_acad_{k}") for k in ("hr", "pedagogy"))):
        raise AccessError(_("This step is not yours to take."))


class HisAcadSheet(models.Model):
    """1.7: the teaching sheet (fiche technique, HR-03), pre-filled from the need, completed
    by the programme head, then sent to the teacher as a PDF."""

    _name = "his.acad.sheet"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teaching Sheet"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    person_id = fields.Many2one("his.person", string="Teacher", readonly=True, index=True)
    applicant_id = fields.Many2one("hr.applicant", string="Application", readonly=True, index=True)
    need_id = fields.Many2one("his.acad.need", string="Teaching Need", readonly=True, index=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True)
    source = fields.Selection(SOURCES, default="classroom_recruitment", required=True, readonly=True)
    state = fields.Selection(
        [("draft", "To Complete"), ("sent", "Sent")], default="draft", required=True, readonly=True, tracking=True
    )
    line_ids = fields.One2many("his.acad.sheet.line", "sheet_id", string="Lines")
    teacher_name = fields.Char(compute="_compute_labels")
    faculty_label = fields.Char(compute="_compute_labels")
    total_hours = fields.Float(compute="_compute_labels")
    total_hours_label = fields.Char(compute="_compute_labels")

    @api.depends("person_id", "applicant_id", "need_id", "line_ids.planned_hours")
    def _compute_labels(self):
        for sheet in self:
            # Faculty Affairs and programme heads have no read on persons (the contract does the same).
            sheet.teacher_name = sheet.person_id.sudo().name or sheet.applicant_id.partner_name or ""
            sheet.faculty_label = sheet.need_id.faculty_id.display_name or ""
            sheet.total_hours = sum(sheet.line_ids.mapped("planned_hours"))
            sheet.total_hours_label = "%g h" % sheet.total_hours

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("A teaching sheet is prepared from a validated application."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].next_by_code("his.acad.sheet") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & SHEET_PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            check_sheet_actor(self.env)
            self._his_check_draft()
        return super().write(vals)

    def _his_check_draft(self):
        if self.filtered(lambda s: s.state != "draft"):
            raise UserError(_("A sent teaching sheet no longer changes."))

    def action_send(self):
        """1.7: the PDF goes to the teacher, Faculty Affairs is told, the need may be covered."""
        check_sheet_actor(self.env)
        self._his_check_draft()
        for sheet in self:
            if not sheet.line_ids:
                raise UserError(_("Add at least one module to the teaching sheet."))
            sheet.need_id.sudo()._his_check_sheet_need()
            app = sheet.applicant_id.sudo()
            # The application's language; a renewal sheet (no application) uses the teacher's.
            lang = his_lang(self.env, (app.partner_id if app else sheet.person_id.sudo().partner_id).lang)
            if not sheet.person_id and app:
                app._his_link_person()
                sheet.sudo().person_id = app.his_staff_person_id
            if not sheet.person_id:
                raise UserError(
                    _(
                        "Confirm who the teacher is first: on the application, use the suggested person or create a new one."
                    )
                )
            pdf, _filetype = (
                self.env["ir.actions.report"]
                .sudo()
                .with_context(lang=lang)
                ._render_py3o("his_hr_academic.report_acad_sheet", sheet.ids)
            )
            attachment = (
                self.env["ir.attachment"]
                .sudo()
                .create(
                    {
                        "name": "teaching_sheet_%s_%s.pdf" % (sheet.teacher_name, sheet.semester_id.display_name),
                        "datas": base64.b64encode(pdf),
                        "res_model": sheet._name,
                        "res_id": sheet.id,
                        "mimetype": "application/pdf",
                    }
                )
            )
            sheet.sudo().state = "sent"
            self.env["his.acad.step"]._his_log(sheet, "Sheet sent")
            if app:
                app.his_acad_state = "sheet_sent"
                app._his_acad_log("Teaching sheet sent", reason=sheet.name)
            # A renewal sheet has no application: the mail goes to the teacher's own address (R7-8).
            email = app.email_from or sheet.person_id.sudo().email
            if email:
                self.env.ref("his_hr_academic.mail_template_acad_sheet").sudo().with_context(lang=lang).send_mail(
                    sheet.id, email_values={"attachment_ids": [(4, attachment.id)], "email_to": email}
                )
            fa = _faculty_affairs_user(self.env)
            if fa:
                name = sheet.teacher_name
                sheet.sudo().activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=fa._his_lang_env()._("Teaching sheet of %s sent: prepare the file and the contract", name),
                    user_id=fa.id,
                )
            sheet.need_id.sudo()._his_check_covered()
        self.env["his.acad.contract"]._his_from_lines(self.line_ids)
        return True


class HisAcadSheetLine(models.Model):
    _name = "his.acad.sheet.line"
    _description = "Teaching Sheet Line"
    _order = "sheet_id, sequence, id"

    sheet_id = fields.Many2one("his.acad.sheet", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    module_id = fields.Many2one("his.academic.module", string="Module", required=True)
    group_id = fields.Many2one("his.academic.group", string="Student Group")
    mode = fields.Selection(MODES, default="classroom", required=True)
    hours_lecture = fields.Float(string="Weekly Lecture Hours")
    hours_td = fields.Float(string="Weekly TD Hours")
    hours_tp = fields.Float(string="Weekly TP Hours")
    weeks = fields.Integer()
    planned_hours = fields.Float(compute="_compute_planned_hours", store=True)
    daypart_ids = fields.Many2many("his.acad.daypart", string="Days")
    mode_label = fields.Char(compute="_compute_labels")
    dayparts_label = fields.Char(compute="_compute_labels")
    contract_id = fields.Many2one("his.acad.contract", string="Contract", readonly=True, index=True, copy=False)
    flp_key = fields.Char(string="HIS_ID", readonly=True, index=True, copy=False, help="Row of the FLP sheet.")
    flp_course_ids = fields.Char(string="FLP Course IDs", readonly=True, copy=False)
    # R6-5: one HIS_ID gives the content line (annex 01) and, with in-class hours, an annex 02 line.
    flp_annex = fields.Selection(
        [("01", "Annex 01"), ("02", "Annex 02")], string="FLP Annex", readonly=True, copy=False
    )
    flp_done = fields.Boolean(string="FLP Stages Done", readonly=True, copy=False)
    # R6-4: the Registrar's progress (0.71 for 71 %) and teacher absences, set by W3.
    att_progress = fields.Float(string="Progress", readonly=True, copy=False, groups=PAY_GROUPS)
    att_absences = fields.Integer(string="Teacher Absences", readonly=True, copy=False, groups=PAY_GROUPS)
    att_import_id = fields.Many2one(
        "his.acad.import", string="Attendance Row", readonly=True, copy=False, groups=PAY_GROUPS
    )
    hours_label = fields.Char(compute="_compute_doc_labels")
    weekly_label = fields.Char(compute="_compute_doc_labels")
    rate_label = fields.Char(compute="_compute_doc_labels", groups=PAY_GROUPS)
    amount_label = fields.Char(compute="_compute_doc_labels", groups=PAY_GROUPS)
    rate_family = fields.Selection(
        [
            ("in_presence", "In-presence"),
            ("flipped_content", "Flipped/Digital content (annex 01)"),
            ("flipped_inclass", "Flipped in-class (annex 02)"),
        ],
        compute="_compute_rate_family",
        store=True,
    )
    # Set when the contract is created, then frozen (R5-3): a later grade or module change
    # never rewrites a contract's rate. Faculty Affairs change them until the generation.
    rate_domain = fields.Char(
        readonly=True,
        groups=PAY_GROUPS,
        help="Teacher's department for in-presence teaching, the module's rate domain for Flipped/Digital.",
    )
    hourly_rate = fields.Float(string="DA per Hour", readonly=True, aggregator=None, groups=PAY_GROUPS)
    planned_amount = fields.Float(
        compute="_compute_planned_amount", store=True, string="Planned Amount (DA)", groups=PAY_GROUPS
    )

    def _compute_doc_labels(self):
        for line in self:
            # Flipped content is paid on the lecture hours only (spec 10): print the hours paid.
            hours = line.hours_lecture * line.weeks if line.rate_family == "flipped_content" else line.planned_hours
            line.hours_label = "%g" % hours
            line.weekly_label = "%g" % (line.hours_lecture + line.hours_td + line.hours_tp)
            line.rate_label = f"{line.hourly_rate:,.0f}".replace(",", "\u202f")
            line.amount_label = f"{line.planned_amount:,.2f}".replace(",", "\u202f")

    @api.depends("mode", "flp_annex")
    def _compute_rate_family(self):
        for line in self:
            if line.flp_annex == "02":
                line.rate_family = "flipped_inclass"
            else:
                line.rate_family = "in_presence" if line.mode in IN_PRESENCE else "flipped_content"

    def _his_default_rate_domain(self):
        self.ensure_one()
        if self.rate_family == "in_presence":
            sheet = self.sheet_id
            faculty = sheet.applicant_id.his_acad_faculty_id or sheet.need_id.faculty_id or self.module_id.faculty_id
            return faculty.code or False
        return self.module_id.rate_domain or False

    def _his_grid_rate(self, raise_if_missing=False):
        """The grid's rate for this line; 0 when the grid lacks it (the check then names it)."""
        self.ensure_one()
        try:
            return self.env["his.acad.rate"]._his_hourly_rate(
                self.rate_family, self.sheet_id.person_id.sudo().rang_academique, self.rate_domain
            )
        except UserError:
            if raise_if_missing:
                raise
            return 0

    def _his_set_rates(self):
        for line in self.sudo():
            line.rate_domain = line._his_default_rate_domain()
            line.hourly_rate = line._his_grid_rate()

    @api.depends("hourly_rate", "planned_hours", "rate_family", "hours_lecture", "weeks")
    def _compute_planned_amount(self):
        for line in self:
            if line.rate_family == "flipped_content":
                # spec 10: content fees = rate x weeks x weekly lecture hours, + 30 % follow-up
                line.planned_amount = line.hourly_rate * line.hours_lecture * line.weeks * (1 + FOLLOW_UP)
            else:
                line.planned_amount = line.hourly_rate * line.planned_hours

    @api.depends("hours_lecture", "hours_td", "hours_tp", "weeks")
    def _compute_planned_hours(self):
        for line in self:
            line.planned_hours = (line.hours_lecture + line.hours_td + line.hours_tp) * line.weeks

    @api.depends("mode", "daypart_ids")
    def _compute_labels(self):
        modes = dict(self._fields["mode"]._description_selection(self.env))
        for line in self:
            line.mode_label = modes.get(line.mode, "")
            line.dayparts_label = ", ".join(line.daypart_ids.mapped("name"))

    @api.constrains("hourly_rate")
    def _check_hourly_rate(self):
        if self.filtered(lambda line: line.hourly_rate < 0):
            raise ValidationError(_("An hourly rate is never negative."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(set(vals) & (RATE_FIELDS | LINE_PROTECTED) for vals in vals_list):
            raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
        lines = super().create(vals_list)
        if not self.env.su:
            check_sheet_actor(self.env)
            lines.sheet_id._his_check_draft()
        return lines

    def write(self, vals):
        if not self.env.su and set(vals) & LINE_PROTECTED:
            raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
        if not self.env.su and set(vals) & RATE_FIELDS:
            if not self.env.user.has_group("his_hr_academic.group_acad_hr"):
                raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
            if set(vals) - RATE_FIELDS or self.filtered(
                lambda line: line.contract_id.state not in ("created", "checked")
            ):
                raise UserError(_("The rate changes before the contract is generated, never after."))
            if "hourly_rate" in vals and (vals["hourly_rate"] or 0) <= 0:
                raise UserError(_("Give an hourly rate above 0 DA."))
            res = super().write(vals)
            if "hourly_rate" not in vals:
                for line in self.sudo():
                    # A domain the grid does not know is refused, never a silent 0 DA.
                    line.hourly_rate = line._his_grid_rate(raise_if_missing=True)
            return res
        if not self.env.su:
            check_sheet_actor(self.env)
            # La feuille d'arrivee aussi : une ligne n'entre pas dans une fiche transmise.
            (self.sheet_id | self.sheet_id.browse(vals.get("sheet_id") or []))._his_check_draft()
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            check_sheet_actor(self.env)
            self.sheet_id._his_check_draft()
        return super().unlink()
