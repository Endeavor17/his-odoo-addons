import base64
import secrets

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError, ValidationError

from .his_acad_import import _faculty_affairs_user
from .his_acad_need import check_group
from .his_person import own_persons

STATES = [
    ("draft", "To Complete"),
    ("priced", "Price to Check"),
    ("to_validate", "To Validate"),
    ("validated", "Validated"),
    ("sent", "Waiting for the Answer"),
    ("accepted", "Accepted"),
    ("declined", "Declined"),
]
HANDED_OVER = "Sheet handed over for the price"
SEASONS_AR = {"fall": "الخريفي", "spring": "الربيعي"}

SOURCES = [
    ("classroom_recruitment", "Classroom Recruitment"),
    ("flp", "FLP Sheet"),
    ("renewal", "Renewal"),
    ("speakers", "Speakers"),
    ("change", "Change"),
]
# A change offer still open: the signing batch waits for its answer (spec 2026-12-17).
OPEN_OFFER_STATES = ("draft", "priced", "to_validate", "validated", "sent")
MODES = [
    ("classroom", "Classroom"),
    ("enhanced", "Enhanced"),
    ("live", "Live"),
    ("flipped", "Flipped"),
    ("digital", "Digital"),
]
IN_PRESENCE = ("classroom", "enhanced", "live")
# Contract states (his.acad.contract), here to avoid a circular import. Modules change until the
# contract goes to the director (spec 2026-12-17)...
OPEN_STATES = ("created", "checked", "documents", "complete", "generated", "convened")
# ...rates and the home university print on it: they change until it is printed.
BEFORE_PRINT = ("created", "checked", "documents", "complete")
FOLLOW_UP = 0.3  # Flipped content: 30 % follow-up on top of the content fees (spec 10)
# Faculty Affairs set the rate until the contract is generated (R5-3).
RATE_FIELDS = {"rate_domain", "hourly_rate", "rate_reason"}
# Pay figures: Faculty Affairs, the director (final review I2; R5-20) and whoever validates the offer.
PAY_GROUPS = "his_hr_academic.group_acad_hr,his_hr_academic.group_acad_director,his_hr_academic.group_acad_validator"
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
    "drop_state",
    "hours_taught",
    "drop_reason",
    "dropped_on",
    "dropped_by_id",
}
# Computed from the hours and the mode: never written, but always set, so checked on the values.
LINE_COMPUTED = {"rate_family", "planned_hours", "planned_amount"}
# Changes only through the buttons (sudo).
SHEET_PROTECTED = {
    "state",
    "changes_id",
    "replaced_by_id",
    "name",
    "person_id",
    "applicant_id",
    "need_id",
    "source",
    "company_id",
    "offer_number",
    "offer_token",
    "offer_pdf",
    "answered_on",
    "answer_reason",
}


def check_sheet_actor(env):
    """Faculty Affairs or a programme head (1.7)."""
    user = env.user
    if not (env.su or any(user.has_group(f"his_hr_academic.group_acad_{k}") for k in ("hr", "pedagogy"))):
        raise AccessError(_("This step is not yours to take."))


class HisAcadSheet(models.Model):
    """1.7: the teaching sheet (HR-03), a priced offer. The programme head completes modules and
    hours, Faculty Affairs check the price, someone else validates it (HR, 2026-12-22), Faculty
    Affairs send it, the teacher accepts or declines."""

    _name = "his.acad.sheet"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin", "his.acad.remind.mixin"]
    _description = "Teaching Sheet"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    person_id = fields.Many2one("his.person", string="Teacher", readonly=True, index=True)
    applicant_id = fields.Many2one("hr.applicant", string="Application", readonly=True, index=True)
    need_id = fields.Many2one("his.acad.need", string="Teaching Need", readonly=True, index=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True)
    source = fields.Selection(SOURCES, default="classroom_recruitment", required=True, readonly=True)
    state = fields.Selection(STATES, default="draft", required=True, readonly=True, tracking=True)
    # The sender's company: the teacher answers from a public page, which has its own.
    company_id = fields.Many2one("res.company", readonly=True)
    offer_number = fields.Char(string="Offer Number", readonly=True, copy=False)
    offer_token = fields.Char(readonly=True, copy=False, index=True, groups="base.group_system")
    offer_pdf = fields.Binary(string="Offer (PDF)", attachment=True, readonly=True, copy=False, groups=PAY_GROUPS)
    offer_url = fields.Char(string="Teacher's Link", compute="_compute_offer_url", groups="base.group_system")
    answered_on = fields.Datetime(string="Answered On", readonly=True, copy=False)
    # "3,600 DA is too low": a refusal often names the pay.
    answer_reason = fields.Text(string="Reason Given", readonly=True, copy=False, groups=PAY_GROUPS)
    can_offer_again = fields.Boolean(compute="_compute_can_offer_again")
    replaced_by_id = fields.Many2one(
        "his.acad.sheet", string="New Offer", readonly=True, copy=False, index="btree_not_null"
    )
    line_ids = fields.One2many("his.acad.sheet.line", "sheet_id", string="Lines")
    # Spec 2026-12-17: an offer that adds to, or replaces lines of, an accepted offer.
    changes_id = fields.Many2one(
        "his.acad.sheet", string="Changes Offer", readonly=True, copy=False, index="btree_not_null"
    )
    teacher_name = fields.Char(compute="_compute_labels")
    faculty_label = fields.Char(compute="_compute_labels")
    total_hours = fields.Float(compute="_compute_labels")
    total_hours_label = fields.Char(compute="_compute_labels")
    total_amount = fields.Float(string="Total (DA)", compute="_compute_offer_labels", groups=PAY_GROUPS)
    # Template fields (HR-03), in Arabic like the document.
    teacher_name_ar = fields.Char(compute="_compute_offer_labels", groups=PAY_GROUPS)
    season_ar = fields.Char(compute="_compute_offer_labels", groups=PAY_GROUPS)
    academic_year = fields.Char(related="semester_id.academic_year")
    rate_sentence = fields.Char(compute="_compute_offer_labels", groups=PAY_GROUPS)
    total_amount_label = fields.Char(compute="_compute_offer_labels", groups=PAY_GROUPS)

    _offer_token_uniq = models.Constraint("unique(offer_token)", "This link already exists.")
    _offer_number_uniq = models.Constraint("unique(offer_number)", "This offer number was just used: send again.")
    _his_reason_methods = ("action_send_back", "action_refuse", "action_record_decline")

    @api.depends("person_id", "semester_id", "line_ids.hourly_rate", "line_ids.planned_amount")
    def _compute_offer_labels(self):
        for sheet in self:
            sheet.teacher_name_ar = sheet.person_id.sudo().nom_arabe or sheet.teacher_name
            sheet.season_ar = SEASONS_AR.get(sheet.semester_id.season, "")
            sheet.total_amount = sum(sheet.line_ids.mapped("planned_amount"))
            sheet.total_amount_label = f"{sheet.total_amount:,.2f}".replace(",", "\u202f")
            rates = {line.rate_label for line in sheet.line_ids}
            # The document quotes one rate; a teacher with several is sent to the table.
            sheet.rate_sentence = (
                f"\u2066{rates.pop()}\u2069 دج للساعة الواحدة"
                if len(rates) == 1
                else "حسب سعر الساعة المبين في الجدول أعلاه"
            )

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
            # Once handed over, the form only sends the rates of existing lines; each line checks them.
            rates_only = set(vals) == {"line_ids"} and all(command[0] == 1 for command in vals["line_ids"])
            if not (rates_only and set(self.mapped("state")) == {"priced"}):
                self._his_check_draft()
        if "semester_id" in vals:
            # The number says the semester (S27ODT-3): another semester, another number.
            self.sudo().filtered(lambda s: s.semester_id.id != vals["semester_id"]).offer_number = False
        return super().write(vals)

    def _his_check_not_own(self):
        """Nobody hands over, prices, sends or records the answer of their own offer."""
        if not self.env.su and self.sudo().person_id & own_persons(self.env):
            raise UserError(_("You cannot change your own teaching: another officer does it."))

    def _his_check_draft(self):
        if self.filtered(lambda s: s.state != "draft"):
            raise UserError(_("A teaching sheet handed over to Faculty Affairs no longer changes."))

    def _his_check_state(self, *states):
        if self.filtered(lambda s: s.state not in states):
            raise UserError(_("This teaching sheet is not at the right step for this action."))

    def _his_log(self, step, decision="done", reason=False):
        self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)
        for sheet in self.filtered("applicant_id"):
            sheet.applicant_id.sudo()._his_acad_log(step, decision=decision, reason=reason or sheet.name)

    def _his_tell_faculty_affairs(self, summary):
        """One open task at a time: the step before is done. `summary(sheet, lang_env)` -> text."""
        self._his_tell(lambda sheet: _faculty_affairs_user(self.env), summary)

    def _his_tell_programme_head(self):
        """Back to the person who handed the sheet over."""

        def head(sheet):
            steps = sheet.his_step_ids.sorted("id").filtered(lambda step: step.step == HANDED_OVER)
            return steps[-1:].user_id.filtered("active")

        self._his_tell(head, lambda sheet, env: env._("Teaching sheet of %s: correct it", sheet.teacher_name))

    def _his_tell(self, user_of, summary=None):
        for sheet in self.sudo():
            sheet.activity_unlink(["mail.mail_activity_data_todo"])
            user = summary and user_of(sheet)
            if user:
                sheet.activity_schedule(
                    "mail.mail_activity_data_todo", summary=summary(sheet, user._his_lang_env()), user_id=user.id
                )

    def _his_link_teacher(self):
        """The rate follows the teacher's grade: the person is known before the price."""
        for sheet in self:
            app = sheet.applicant_id.sudo()
            if not sheet.person_id and app:
                app._his_link_person()
                sheet.sudo().person_id = app.his_staff_person_id
            if not sheet.person_id:
                raise UserError(
                    _(
                        "Confirm who the teacher is first: on the application, use the suggested person or create a new one."
                    )
                )

    def action_submit(self):
        """1.7: modules and hours are complete; Faculty Affairs check the price."""
        check_sheet_actor(self.env)
        self._his_check_state("draft")
        self._his_check_not_own()
        for sheet in self:
            if not sheet.line_ids:
                raise UserError(_("Add at least one module to the teaching sheet."))
            sheet.need_id.sudo()._his_check_sheet_need()
        self._his_check_replacements()
        self._his_link_teacher()
        self.line_ids._his_set_rates(keep_exceptions=True)
        self.sudo().state = "priced"
        self._his_log(HANDED_OVER)
        self._his_tell_faculty_affairs(
            lambda sheet, env: env._("Teaching sheet of %s: check the price and send the offer", sheet.teacher_name)
        )
        return True

    def action_open_send_back(self):
        return self._his_open_reason("action_send_back", _("Send Back to the Programme Head"))

    def action_send_back(self, reason=False):
        check_group(self.env, "hr")
        self._his_check_state("priced")
        self._his_log("Sheet sent back", decision="rejected", reason=reason)
        self.line_ids._his_drop_idle_reasons()
        self.sudo().state = "draft"
        self._his_tell_programme_head()
        return True

    # --- validation (HR, 2026-12-22) -------------------------------------------------------

    def _his_check_offer(self):
        """What must hold when the offer is submitted, and still when it is sent."""
        self._his_check_not_own()
        self._his_check_replacements()
        for sheet in self:
            sheet.need_id.sudo()._his_check_sheet_need()
            sheet.line_ids._his_check_offer_rates()

    def action_submit_validation(self):
        """The price is right: someone else validates the offer before the teacher receives it."""
        check_group(self.env, "hr")
        self._his_check_state("priced")
        self._his_check_offer()
        users = self.env.ref("his_hr_academic.group_acad_validator").sudo().all_user_ids
        users = users.filtered(lambda u: u.active and not u.share).sorted("id")
        # Nobody validates their own offer: the to-do goes to someone who may act.
        validators = {
            sheet: users.filtered(lambda u, s=sheet: s.sudo().person_id not in own_persons(self.env(user=u)))[:1]
            for sheet in self
        }
        if not all(validators.values()):
            raise UserError(
                _("Nobody validates the offers: an administrator gives the role Faculty Affairs (Offer Validation).")
            )
        self.sudo().state = "to_validate"
        self._his_log("Offer submitted for validation")
        self._his_tell(
            lambda sheet: validators[sheet],
            lambda sheet, env: env._("Teaching offer of %s: validate it", sheet.teacher_name),
        )
        return True

    def action_validate(self):
        check_group(self.env, "validator")
        self.check_access("write")
        self._his_check_state("to_validate")
        self._his_check_not_own()
        seen = self.env.context.get("his_seen_total")
        if seen is not None and round(seen, 2) != round(sum(self.mapped("total_amount")), 2):
            raise UserError(_("The price changed since you opened this offer: reload the page and check it again."))
        self.sudo().state = "validated"
        self._his_log("Offer validated", decision="approved")
        self._his_tell_faculty_affairs(
            lambda sheet, env: env._("Teaching offer of %s validated: send it", sheet.teacher_name)
        )
        return True

    def action_open_refuse(self):
        return self._his_open_reason("action_refuse", _("Send Back to Correct"))

    def action_refuse(self, reason=False):
        check_group(self.env, "validator")
        self.check_access("write")
        self._his_check_state("to_validate")
        self._his_check_not_own()
        self._his_log("Offer not validated", decision="rejected", reason=reason)
        self.sudo().state = "priced"
        self._his_tell_faculty_affairs(
            lambda sheet, env: env._("Teaching offer of %s not validated: correct it", sheet.teacher_name)
        )
        return True

    def _his_offer_number(self):
        """F26ODT-12, S27ODT-1: Faculty Affairs' own series, one per semester."""
        self.ensure_one()
        semester = self.semester_id
        code = f"his.acad.offer.{semester.id}"
        Sequence = self.env["ir.sequence"].sudo()
        if not Sequence.search_count([("code", "=", code)], limit=1):
            prefix = "%s%02dODT-" % ("F" if semester.season == "fall" else "S", semester.date_start.year % 100)
            Sequence.create(
                {
                    "name": f"Teaching offers {semester.name}",
                    "code": code,
                    "prefix": prefix,
                    "implementation": "no_gap",
                    "company_id": False,
                }
            )
        return Sequence.next_by_code(code)

    def action_send(self):
        """The priced offer to the teacher: the PDF and a personal link to accept or decline."""
        check_group(self.env, "hr")
        self._his_check_state("validated")
        self._his_check_offer()
        Report = self.env["ir.actions.report"].sudo().with_context(lang=his_lang(self.env, "ar_001"))
        for sheet in self:
            sheet.line_ids._his_drop_idle_reasons()
            person = sheet.person_id.sudo()
            email = sheet._his_teacher_email()
            if not email:
                raise UserError(_("%s has no e-mail address: add it on the teacher's record first.", person.name))
            sheet.sudo().write(
                {
                    "company_id": self.env.company.id,
                    "offer_number": sheet.offer_number or sheet._his_offer_number(),
                    "offer_token": secrets.token_urlsafe(32),
                    "answered_on": False,
                    "answer_reason": False,
                }
            )
            pdf, _filetype = Report._render_py3o("his_hr_academic.report_acad_sheet", sheet.ids)
            data = base64.b64encode(pdf)
            sheet.sudo().write({"offer_pdf": data, "state": "sent"})
            sheet.line_ids._his_log_exceptions()
            # Not linked to the sheet: programme heads read it, and the offer shows the pay.
            attachment = (
                self.env["ir.attachment"]
                .sudo()
                .create({"name": f"HR-03_{sheet.offer_number}.pdf", "datas": data, "mimetype": "application/pdf"})
            )
            sheet._his_offer_mail("mail_template_acad_sheet", attachment_ids=[(4, attachment.id)])
            if sheet.applicant_id:
                sheet.applicant_id.sudo().his_acad_state = "sheet_sent"
        self._his_log("Offer sent")
        self._his_tell_faculty_affairs(None)
        return True

    def _his_offer_mail(self, name, **values):
        self.ensure_one()
        template = self.env.ref(f"his_hr_academic.{name}").sudo().with_context(lang=self._his_teacher_lang())
        template.send_mail(
            self.id,
            email_values={
                "email_to": self._his_teacher_email(),
                "model": False,
                "res_id": False,
                # Without a record, a reply to the catch-all bounces: it goes to the sender.
                "reply_to": self.env.user.email_formatted or self.env.company.email_formatted,
                **values,
            },
        )

    # --- reminder button (his.acad.remind.mixin) --------------------------------------------

    def _his_remind_ready(self):
        return self.state == "sent"

    def _his_remind_email(self):
        return self._his_teacher_email()

    def _his_remind_send(self):
        self._his_offer_mail("mail_template_acad_sheet_reminder")

    def _his_teacher_email(self):
        """A renewal sheet has no application: the teacher's own address then (R7-8)."""
        self.ensure_one()
        return self.applicant_id.sudo().email_from or self.person_id.sudo().email or False

    def _his_teacher_lang(self):
        app = self.applicant_id.sudo()
        # The application's language; a renewal sheet (no application) uses the teacher's.
        return his_lang(self.env, (app.partner_id if app else self.person_id.sudo().partner_id).lang)

    def _compute_offer_url(self):
        for sheet in self:
            token = sheet.sudo().offer_token
            sheet.offer_url = f"{sheet.get_base_url()}/his/acad/offer/{token}" if token else False

    def _his_answer(self, accepted, reason=False):
        """The teacher's answer, from the link or recorded by Faculty Affairs. False when the offer
        was already answered or taken back: two clicks give one answer."""
        self.ensure_one()
        self.flush_recordset(["state"])
        self.env.cr.execute("SELECT state FROM his_acad_sheet WHERE id = %s FOR UPDATE", [self.id])
        if self.env.cr.fetchone()[0] != "sent":
            self.invalidate_recordset(["state"])
            return False
        sheet = self.sudo().with_company(self.company_id)
        reason = (reason or "").strip()[:2000] or False
        sheet.write(
            {
                "state": "accepted" if accepted else "declined",
                "answered_on": fields.Datetime.now(),
                "answer_reason": reason,
            }
        )
        if accepted:
            sheet._his_log("Offer accepted", decision="approved", reason=reason)
            sheet._his_tell_faculty_affairs(
                lambda s, env: env._("%s accepted the offer: prepare the file and the contract", s.teacher_name)
            )
            replaced = sheet.line_ids.replaces_line_id
            if replaced:
                replaced.write(
                    {
                        "drop_state": "replaced",
                        "hours_taught": 0,
                        "drop_reason": f"Replaced by offer {sheet.offer_number or sheet.name}",
                        "dropped_on": fields.Date.context_today(sheet),
                    }
                )
                for line in replaced:
                    sheet.env["his.acad.step"]._his_log(line, "Module replaced", reason=line.drop_reason)
                replaced.sheet_id.need_id._his_check_uncovered()
            sheet.need_id._his_check_covered()
            sheet.env["his.acad.contract"]._his_from_lines(sheet.line_ids)
            # The receiving contract was reprinted by _his_from_lines; the replaced line's too.
            (replaced.contract_id - sheet.line_ids.contract_id)._his_refresh_documents()
        else:
            # Programme heads read the decisions: the reason itself stays on the offer.
            sheet._his_log("Offer declined", decision="rejected", reason="Reason on the offer (Faculty Affairs)")
            sheet._his_tell_faculty_affairs(
                lambda s, env: env._("%s declined the offer: revise it or look for another teacher", s.teacher_name)
            )
        return True

    def _his_record_answer(self, accepted, reason):
        check_group(self.env, "hr")
        self._his_check_state("sent")
        self._his_check_not_own()
        for sheet in self:
            if not sheet._his_answer(accepted, reason):
                raise UserError(_("The teacher has just answered this offer."))
        return True

    def action_record_accept(self):
        """An answer given by phone or on paper."""
        return self._his_record_answer(True, _("Recorded by Faculty Affairs"))

    def action_open_record_decline(self):
        return self._his_open_reason("action_record_decline", _("Record the Refusal"))

    def action_record_decline(self, reason=False):
        return self._his_record_answer(False, reason)

    def action_change_modules(self):
        """Spec 2026-12-17: an offer for the modules that change (added, or replacing a line);
        the open one is reopened rather than doubled."""
        check_sheet_actor(self.env)
        self.ensure_one()
        self.check_access("write")  # the company rule, before the sudo below
        if self.state != "accepted" or self.source == "flp":
            raise UserError(_("Modules change from an accepted offer (FLP rows follow the FLP sheet)."))
        self._his_check_not_own()
        Sheet = self.sudo()
        change = Sheet.search(
            [
                ("source", "=", "change"),
                ("person_id", "=", self.person_id.id),
                ("semester_id", "=", self.semester_id.id),
                ("state", "in", OPEN_OFFER_STATES),
            ],
            order="id desc",
            limit=1,
        )
        if not change:
            change = Sheet.create(
                {
                    "person_id": self.person_id.id,
                    "applicant_id": self.applicant_id.id,
                    "need_id": self.need_id.id,
                    "semester_id": self.semester_id.id,
                    "source": "change",
                    "changes_id": self.id,
                }
            )
            self._his_log("Change offer prepared", reason=change.name)
        elif change.changes_id != self:
            # A change offer left open by a cancel follows the offer in force (final review I3).
            change.changes_id = self
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": change.id, "view_mode": "form"}

    def _his_check_replacements(self):
        """A change line replaces an open line of the same teacher and semester, never an FLP row."""
        for sheet in self.sudo():
            targets = sheet.line_ids.replaces_line_id
            if targets and sheet.source != "change":
                raise UserError(_("Only a change offer replaces modules."))
            if len(targets) != len(sheet.line_ids.filtered("replaces_line_id")):
                raise UserError(_("Two modules of this offer replace the same module."))
            contracts = sheet.changes_id.line_ids.contract_id
            if sheet.source == "change" and contracts and set(contracts.mapped("state")) == {"cancelled"}:
                raise UserError(
                    _(
                        "The contract of %(teacher)s was cancelled: use Prepare a New Offer on %(offer)s instead.",
                        teacher=sheet.teacher_name,
                        offer=sheet.changes_id.offer_number or sheet.changes_id.name,
                    )
                )
        for line in self.sudo().line_ids.filtered("replaces_line_id"):
            old = line.replaces_line_id
            if (
                old.sheet_id.person_id != line.sheet_id.person_id
                or old.sheet_id.semester_id != line.sheet_id.semester_id
            ):
                raise UserError(_("%s replaces a module of another teacher or semester.", line.module_id.name))
            if old.sheet_id == line.sheet_id or old.sheet_id.state != "accepted":
                raise UserError(_("%s replaces a module that was never accepted.", line.module_id.name))
            old._his_check_changeable()

    def action_revise(self):
        """Takes back an offer without answer, or declined, to correct it; its link stops working.
        One not sent yet only goes back to its price."""
        check_group(self.env, "hr")
        self._his_check_state("to_validate", "validated", "sent", "declined")
        unsent = self.filtered(lambda sheet: sheet.state in ("to_validate", "validated"))
        if unsent:
            unsent.sudo().state = "priced"
            unsent._his_log("Offer taken back")
            unsent._his_tell_faculty_affairs(
                lambda sheet, env: env._("Teaching sheet of %s: check the price and send the offer", sheet.teacher_name)
            )
            return (self - unsent).action_revise() if self - unsent else True
        self.sudo().write({"state": "draft", "offer_token": False, "offer_pdf": False, "answered_on": False})
        self._his_log("Offer taken back")
        self._his_tell_programme_head()
        return True

    @api.depends("state", "source", "replaced_by_id", "line_ids.contract_id.state")
    def _compute_can_offer_again(self):
        for sheet in self:
            contracts = sheet.sudo().line_ids.contract_id
            sheet.can_offer_again = (
                sheet.state == "accepted"
                and sheet.source != "flp"
                and not sheet.replaced_by_id
                and bool(contracts)
                and set(contracts.mapped("state")) == {"cancelled"}
            )

    def action_offer_again(self):
        """An accepted offer whose contract was cancelled: a new sheet with the teaching in force on
        the cancelled contracts (change lines in, dropped and replaced lines out); every offer copied
        stays with the cancelled contract as its history and points to the new one."""
        check_group(self.env, "hr")
        self.ensure_one()
        if self.replaced_by_id:
            raise UserError(
                _("A new offer already exists for this teacher: continue from %s.", self.replaced_by_id.sudo().name)
            )
        if not self.can_offer_again:
            raise UserError(_("Cancel the contract first."))
        kept = (
            "module_id",
            "group_id",
            "mode",
            "hours_lecture",
            "hours_td",
            "hours_tp",
            "weeks",
            "hourly_rate",
            "rate_reason",
        )
        # The cancelled contracts of the teacher's offer, its main and amendments included (spec
        # follow-ups 2026-12-17): any of their offers may be the one clicked.
        contracts = self.sudo().line_ids.contract_id
        contracts |= contracts.parent_id | contracts.search(
            [("parent_id", "in", (contracts | contracts.parent_id).ids)]
        )
        contracts = contracts.filtered(lambda contract: contract.state == "cancelled")
        offers = contracts.line_ids.sheet_id.filtered(lambda sheet: sheet.source != "flp" and not sheet.replaced_by_id)
        lines = contracts.line_ids.filtered(
            lambda line: not line.drop_state and not line.flp_key and line.sheet_id in offers
        ).sorted("id")
        # The new offer is a whole offer: it takes the first offer's origin, never "Change".
        root = (
            offers.filtered(lambda sheet: sheet.source != "change").sorted("id")[:1]
            or self.sudo().changes_id
            or self.sudo()
        )
        new = self.sudo().create(
            {
                "person_id": self.person_id.id,
                "applicant_id": root.applicant_id.id,
                "need_id": root.need_id.id,
                "semester_id": self.semester_id.id,
                "source": root.source if root.source != "change" else "classroom_recruitment",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            **line._convert_to_write({k: line[k] for k in kept}),
                            "daypart_ids": [(6, 0, line.daypart_ids.ids)],
                        },
                    )
                    for line in lines
                ],
            }
        )
        (offers | self.sudo()).filtered(lambda sheet: not sheet.replaced_by_id).replaced_by_id = new
        self._his_log("New offer prepared", reason=new.name)
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": new.id, "view_mode": "form"}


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
    # On a change offer: the teacher's line this one replaces (empty = a new module).
    replaces_line_id = fields.Many2one(
        "his.acad.sheet.line",
        string="Replaces",
        domain="[('sheet_id.person_id', '=', parent.person_id), ('sheet_id.semester_id', '=', parent.semester_id),"
        " ('sheet_id.state', '=', 'accepted'), ('drop_state', '=', False), ('flp_key', '=', False)]",
        copy=False,
        index="btree_not_null",
    )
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
    # Spec 2026-12-17: a module dropped before signing keeps its line with the hours taught; a line
    # a change offer replaced is neither printed nor paid.
    drop_state = fields.Selection([("dropped", "Dropped"), ("replaced", "Replaced")], readonly=True, copy=False)
    hours_taught = fields.Float(readonly=True, copy=False)
    drop_reason = fields.Text(readonly=True, copy=False)
    dropped_on = fields.Date(readonly=True, copy=False)
    dropped_by_id = fields.Many2one("res.users", string="Dropped By", readonly=True, copy=False)
    is_printed = fields.Boolean(compute="_compute_is_printed")
    hours_label = fields.Char(compute="_compute_doc_labels")
    weekly_label = fields.Char(compute="_compute_doc_labels")
    rate_label = fields.Char(compute="_compute_doc_labels", groups=PAY_GROUPS)
    amount_label = fields.Char(compute="_compute_doc_labels", groups=PAY_GROUPS)
    # What the contract counts: planned for an open line, taught for a dropped one, none if replaced.
    effective_hours = fields.Float(string="Hours Counted", compute="_compute_doc_labels")
    effective_amount = fields.Float(string="Amount Counted (DA)", compute="_compute_doc_labels", groups=PAY_GROUPS)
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
    rate_locked = fields.Boolean(compute="_compute_rate_locked", help="The teacher accepted this rate.")
    grid_rate = fields.Float(string="Grid Rate", compute="_compute_grid_rate", groups=PAY_GROUPS)
    rate_reason = fields.Char(
        string="Reason of the Exception", groups=PAY_GROUPS, help="Why this rate is not the one of the grid."
    )
    planned_amount = fields.Float(
        compute="_compute_planned_amount", store=True, string="Planned Amount (DA)", groups=PAY_GROUPS
    )

    @api.depends("module_id", "group_id", "planned_hours", "sheet_id")
    def _compute_display_name(self):
        # Final review I4: "Replaces" lists lines a person can tell apart (two groups of one module).
        for line in self:
            parts = [f"{line.module_id.code or ''} {line.module_id.name or ''}".strip()]
            if line.group_id:
                parts.append(line.group_id.name)
            parts.append("%g h" % line.planned_hours)
            line.display_name = " · ".join(parts)

    @api.depends("drop_state", "hours_taught")
    def _compute_is_printed(self):
        for line in self:
            line.is_printed = not line.drop_state or (line.drop_state == "dropped" and line.hours_taught > 0)

    def _his_effective_hours(self):
        """The hours the contract counts: taught for a dropped module, none for a replaced one."""
        self.ensure_one()
        if self.drop_state == "dropped":
            return self.hours_taught
        return 0.0 if self.drop_state == "replaced" else self.planned_hours

    @api.depends(
        "hours_lecture",
        "hours_td",
        "hours_tp",
        "weeks",
        "rate_family",
        "hourly_rate",
        "planned_amount",
        "drop_state",
        "hours_taught",
    )
    def _compute_doc_labels(self):
        for line in self:
            # Flipped content is paid on the lecture hours only (spec 10): print the hours paid.
            hours = line.hours_lecture * line.weeks if line.rate_family == "flipped_content" else line.planned_hours
            if line.drop_state == "dropped":
                hours = line.hours_taught
            line.hours_label = "%g" % hours
            line.weekly_label = "%g" % (line.hours_lecture + line.hours_td + line.hours_tp)
            line.rate_label = f"{line.hourly_rate:,.0f}".replace(",", "\u202f")
            amount = line.hours_taught * line.hourly_rate if line.drop_state == "dropped" else line.planned_amount
            line.amount_label = f"{amount:,.2f}".replace(",", "\u202f")
            line.effective_hours = line._his_effective_hours()
            line.effective_amount = 0.0 if line.drop_state == "replaced" else amount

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

    @api.depends("rate_family", "rate_domain", "sheet_id.person_id")
    def _compute_grid_rate(self):
        for line in self:
            line.grid_rate = line._his_grid_rate()

    def _his_check_offer_rates(self):
        """Faculty Affairs may leave the grid, never silently: an exception has its reason."""
        for line in self:
            if line.hourly_rate <= 0:
                raise UserError(_("%s has no hourly rate: type it before sending the offer.", line.module_id.name))
            if line.hourly_rate != line.grid_rate and not (line.rate_reason or "").strip():
                raise UserError(
                    _(
                        "%(module)s: %(rate)s DA is not the grid's rate (%(grid)s DA). Give the reason of the exception.",
                        module=line.module_id.name,
                        rate="%g" % line.hourly_rate,
                        grid="%g" % line.grid_rate,
                    )
                )

    def _his_log_exceptions(self):
        # On the line, not the sheet: programme heads read the sheet's decisions.
        for line in self.filtered(lambda line: line.hourly_rate != line.grid_rate):
            self.env["his.acad.step"]._his_log(
                line,
                "Rate exception",
                reason=f"{line.hourly_rate:g} DA / {line.grid_rate:g} DA: {line.rate_reason}",
            )

    @api.depends("sheet_id.state", "sheet_id.answered_on")
    def _compute_rate_locked(self):
        for line in self:
            line.rate_locked = line.sheet_id.state == "accepted" and bool(line.sheet_id.answered_on)

    def _his_drop_idle_reasons(self):
        """A reason typed on a line that kept the grid's rate is no exception."""
        self.sudo().filtered(lambda line: line.rate_reason and line.hourly_rate == line.grid_rate).rate_reason = False

    def _his_set_rates(self, keep_exceptions=False):
        # The rate of an accepted offer is the contract's rate.
        for line in self.sudo().filtered(lambda line: not line.rate_locked):
            line.rate_domain = line._his_default_rate_domain()
            if keep_exceptions and line.rate_reason and line.hourly_rate:
                continue
            old = line.replaces_line_id
            if old.rate_reason and old.module_id == line.module_id and old.rate_domain == line.rate_domain:
                # The same module, more or fewer hours: the exception accepted for it still holds.
                offer = old.sheet_id
                line.write(
                    {
                        "hourly_rate": old.hourly_rate,
                        "rate_reason": f"Carried over from {offer.offer_number or offer.name}: {old.rate_reason}",
                    }
                )
            else:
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

    # --- Spec 2026-12-17: Drop button -------------------------------------------------

    def _his_hours_taught_default(self):
        """The hours the pay run would count today: planned hours x the Registrar's progress (never
        above 100 %), less the absences at the company's hours per absence; 0 with no progress."""
        self.ensure_one()
        line = self.sudo()
        if not line.att_import_id:
            return 0.0
        company = line.contract_id.company_id or self.env.company
        hours = line.planned_hours * min(line.att_progress, 1.0) - line.att_absences * company.his_acad_absence_hours
        return max(0.0, hours)

    def _his_check_own_line(self):
        if self.sudo().sheet_id.person_id & own_persons(self.env):
            raise UserError(_("You cannot change your own teaching: another officer does it."))

    def _his_check_changeable(self):
        """A line of an accepted offer, still taught, on a contract the director has not received."""
        for line in self.sudo():
            if line.sheet_id.state != "accepted" or line.sheet_id.source == "flp" or line.flp_key:
                raise UserError(_("Only a module of an accepted offer changes here (FLP rows follow the FLP sheet)."))
            if line.drop_state:
                raise UserError(_("%s is already dropped or replaced.", line.module_id.name))
            if line.contract_id.state not in OPEN_STATES:
                raise UserError(
                    _("The contract of %s is with the director or signed: it no longer changes.", line.module_id.name)
                )

    def action_his_drop(self, reason, hours_taught):
        """The module leaves the teacher's semester; its line stays with the hours taught."""
        check_sheet_actor(self.env)
        self.ensure_one()
        self.check_access("write")  # the company rule, before the sudo below
        self._his_check_own_line()
        reason = (reason or "").strip()
        if not reason:
            raise UserError(_("Give the reason for this decision."))
        # Two officers at once: the second waits, then finds the line dropped.
        self.env.cr.execute("SELECT id FROM his_acad_sheet_line WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(["drop_state"])
        self._his_check_changeable()
        line = self.sudo()
        if line.search_count(
            [("replaces_line_id", "=", line.id), ("sheet_id.state", "in", OPEN_OFFER_STATES)], limit=1
        ):
            raise UserError(
                _(
                    "A change offer still waiting replaces %s: answer or take back that offer first.",
                    line.module_id.name,
                )
            )
        hours_taught = hours_taught or 0.0
        if hours_taught < 0 or hours_taught > line.planned_hours:
            raise UserError(
                _("The hours taught are between 0 and the %(hours)g hours planned.", hours=line.planned_hours)
            )
        line.write(
            {
                "drop_state": "dropped",
                "hours_taught": hours_taught,
                "drop_reason": reason,
                "dropped_on": fields.Date.context_today(self),
                "dropped_by_id": self.env.uid,
            }
        )
        trace = f"{line.module_id.code or line.module_id.name}: {hours_taught:g} h taught. {reason}"
        self.env["his.acad.step"]._his_log(line, "Module dropped", reason=trace)
        line.contract_id._his_log("Module dropped", reason=trace)
        email = line.sheet_id._his_teacher_email()
        if email:
            self.env.ref("his_hr_academic.mail_template_acad_module_dropped").sudo().with_context(
                lang=line.sheet_id._his_teacher_lang()
            ).send_mail(
                line.id,
                email_values={
                    "email_to": email,
                    # The line has no mail thread: a reply goes to the officer, not the catch-all.
                    "model": False,
                    "res_id": False,
                    "reply_to": self.env.user.email_formatted or self.env.company.email_formatted,
                },
            )
        else:
            self.env["his.acad.step"]._his_log(line, "Teacher not told: no email address")
        line.sheet_id.need_id._his_check_uncovered()
        line.contract_id._his_refresh_documents()
        return True

    def action_his_change_group(self, group):
        """Spec 2026-12-17: another student group for the same module and hours; the contracts do
        not print the group, so nothing is reprinted."""
        check_sheet_actor(self.env)
        self.ensure_one()
        self.check_access("write")
        self._his_check_own_line()
        self._his_check_changeable()
        line = self.sudo()
        before = line.group_id.display_name or "-"
        line.group_id = group
        self.env["his.acad.step"]._his_log(line, "Group changed", reason=f"{before} -> {group.display_name or '-'}")
        return True

    def action_open_change_group(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Change the Group"),
            "res_model": "his.acad.group.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_line_id": self.id},
        }

    def action_open_drop(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Drop the Module"),
            "res_model": "his.acad.drop.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_line_id": self.id},
        }

    @api.constrains("hourly_rate")
    def _check_hourly_rate(self):
        if self.filtered(lambda line: line.hourly_rate < 0):
            raise ValidationError(_("An hourly rate is never negative."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(set(vals) & (RATE_FIELDS | LINE_PROTECTED | LINE_COMPUTED) for vals in vals_list):
            raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
        lines = super().create(vals_list)
        if not self.env.su:
            # On the result too: a default_* of the context or a personal default is not in the values.
            if any(line[f] for line in lines.sudo() for f in RATE_FIELDS | LINE_PROTECTED):
                raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
            check_sheet_actor(self.env)
            lines.sheet_id._his_check_draft()
        return lines

    def write(self, vals):
        if not self.env.su and set(vals) & (LINE_PROTECTED | LINE_COMPUTED):
            raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
        if not self.env.su and set(vals) & RATE_FIELDS:
            if not self.env.user.has_group("his_hr_academic.group_acad_hr"):
                raise AccessError(_("Rates and contract links are set by Odoo and Faculty Affairs."))
            self.sheet_id._his_check_not_own()
            if self.filtered("rate_locked"):
                raise UserError(_("The teacher accepted this rate: it no longer changes."))
            if set(vals) - RATE_FIELDS or self.filtered(
                lambda line: line.sheet_id.state != "priced" and line.contract_id.state not in BEFORE_PRINT
            ):
                raise UserError(_("The rate changes before the contract is printed, never after."))
            if "hourly_rate" in vals and (vals["hourly_rate"] or 0) <= 0:
                raise UserError(_("Give an hourly rate above 0 DA."))
            domains = {line: line.rate_domain for line in self}
            res = super().write(vals)
            for line, before in domains.items():
                if line.rate_domain != before:
                    self.env["his.acad.step"]._his_log(
                        line, "Rate domain changed", reason=f"{before or '-'} -> {line.rate_domain or '-'}"
                    )
            if "rate_domain" in vals and "hourly_rate" not in vals:
                for line in self.sudo():
                    # A domain the grid does not know is refused, never a silent 0 DA.
                    line.hourly_rate = line._his_grid_rate(raise_if_missing=True)
            return res
        if not self.env.su:
            check_sheet_actor(self.env)
            self.sheet_id._his_check_not_own()
            # La feuille d'arrivee aussi : une ligne n'entre pas dans une fiche transmise.
            (self.sheet_id | self.sheet_id.browse(vals.get("sheet_id") or []))._his_check_draft()
            # An exception was agreed for this module in this mode, not for another one.
            self.sudo().filtered(
                lambda line: (
                    line.rate_reason
                    and (
                        vals.get("module_id", line.module_id.id) != line.module_id.id
                        or vals.get("mode", line.mode) != line.mode
                    )
                )
            ).rate_reason = False
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            check_sheet_actor(self.env)
            self.sheet_id._his_check_draft()
        return super().unlink()
