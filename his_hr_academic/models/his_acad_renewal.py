import logging
from datetime import date, timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, ConcurrencyError, UserError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from .his_acad_contract import SIGNED_STATES
from .his_acad_contract import STATES as CONTRACT_STATES
from .his_acad_need import check_group
from .his_acad_profile import CAMPUS_FIELDS, MAX_ONLINE_WISHES
from .his_acad_sheet_row import renewal_row
from .his_acad_wish import wish_dicts
from .his_person import own_persons
from .hr_applicant import MAX_WISHES

_logger = logging.getLogger(__name__)

RENEWAL_STATES = [
    ("form_sent", "Survey Sent"),
    ("answered", "Answer Received"),
    ("continue", "Continuation Decided"),
    ("ended", "Collaboration Ended"),
    ("assigned", "Modules Assigned"),
    ("collected", "File Collected"),
    ("archived", "Archived"),
]
OPEN_STATES = ("form_sent", "answered")
# Contracts whose teachers are asked (R7-5): signed or later.
TAUGHT_STATES = ("signed", "copies", "notified", "handed")
# Le chemin montre a l'enseignant (spec 2026-12-25, 3) : l'etape en cours pour chaque phrase ; une
# phrase absente d'ici n'a plus d'etapes devant elle.
PATH_STEPS = ("answer", "decision", "offer", "contract", "signature")
NOTE_STEP = {
    "answer": "answer",
    "decision": "decision",
    "offer": "offer",
    "offer_sent": "offer",
    "contract": "contract",
    "to_sign": "signature",
    "signed_by_you": "signature",
    "signed": "done",
}
# Contrats que l'enseignant ne voit pas encore dans son espace.
UNSEEN_STATES = ("created", "checked", "sent")
REMINDER_DAYS = 3
MAX_WEEKLY_HOURS = 40
# Faculty Affairs write only the archive box; everything else changes through the buttons (sudo).
RENEWAL_HR_FIELDS = {"archive_box"}


class HisAcadRenewal(models.Model):
    """10.1-11.1 (spec 8.4): the end-of-semester renewal of one teacher: survey in the teacher
    portal, the programme head's decision, the next semester's modules or the end of the
    collaboration."""

    _name = "his.acad.renewal"
    _inherit = [
        "mail.thread",
        "mail.activity.mixin",
        "his.acad.steps.mixin",
        "his.acad.profile.mixin",
        "his.acad.remind.mixin",
    ]
    _description = "Teacher Renewal"
    _order = "id desc"

    name = fields.Char(compute="_compute_name")
    person_id = fields.Many2one("his.person", string="Teacher", required=True, readonly=True, index=True)
    # Programme heads and Faculty Affairs have no read on persons: the search bar searches this copy.
    teacher_name = fields.Char(related="person_id.name", store=True, string="Teacher Name")
    employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, readonly=True, index=True)
    next_semester_id = fields.Many2one("his.academic.semester", string="Next Semester", readonly=True)
    deadline = fields.Date(related="semester_id.renewal_deadline", string="Answer By")
    state = fields.Selection(RENEWAL_STATES, default="form_sent", required=True, readonly=True, tracking=True)
    continue_wish = fields.Selection(
        [("yes", "Yes"), ("no", "No")], string="Wishes to Continue", readonly=True, tracking=True
    )
    wish_ids = fields.One2many("his.acad.wish", "renewal_id", string="Wished Modules", readonly=True)
    daypart_ids = fields.Many2many("his.acad.daypart", string="Available Half-Days", readonly=True)
    weekly_hours = fields.Integer(string="Weekly Hours Available", readonly=True)
    hours_unknown = fields.Boolean(string="Hours Not Known Yet", readonly=True)
    days_unknown = fields.Boolean(string="Days Not Known Yet", readonly=True)
    # Le formulaire Google des enseignants en entier (profil toujours, departement et Campus+ sur « oui »).
    his_acad_phone = fields.Char(string="Phone", readonly=True)
    his_acad_grade = fields.Selection("_selection_his_acad_grade", string="Academic Rank", readonly=True)
    faculty_id = fields.Many2one("his.faculty", string="Department", readonly=True)
    online_wish_ids = fields.One2many(
        "his.acad.wish", "renewal_id", domain=[("online", "=", True)], string="Online Modules", readonly=True
    )
    answered_at = fields.Datetime(string="Answered At", readonly=True)
    comment = fields.Text(readonly=True)
    answered_on = fields.Date(readonly=True)
    reminded = fields.Boolean(readonly=True, copy=False)
    condition = fields.Text(string="Condition", readonly=True, help="Condition of a conditional continuation.")
    archive_box = fields.Char(string="Archive Box", help="Where the paper file is kept.")
    sheet_id = fields.Many2one("his.acad.sheet", string="Next Teaching Sheet", readonly=True)
    remark_ids = fields.Many2many("his.acad.remark", compute="_compute_remark_ids", string="Remarks")

    _his_reason_methods = ("action_his_end", "action_his_continue_conditional")

    _person_semester_unique = models.Constraint(
        "UNIQUE(person_id, semester_id)", "This teacher already has a renewal for this semester."
    )

    @api.depends("person_id", "semester_id")
    def _compute_name(self):
        # Names only, in sudo: Faculty Affairs and programme heads have no read on persons.
        for renewal in self:
            renewal.name = f"{renewal.person_id.sudo().name or ''} · {renewal.semester_id.display_name or ''}"

    @api.depends("person_id")
    @api.depends_context("uid")
    def _compute_remark_ids(self):
        # R7-7: the teacher's remark history, read with the reader's own rights.
        Remark = self.env["his.acad.remark"]
        readable = Remark.has_access("read")
        for renewal in self:
            renewal.remark_ids = Remark.search([("person_id", "=", renewal.person_id.id)]) if readable else Remark

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("Renewals are opened from the semester by Faculty Affairs."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and set(vals) - RENEWAL_HR_FIELDS:
            raise AccessError(_("This step changes through its buttons only."))
        if not self.env.su and self.filtered(lambda r: r.state == "archived"):
            raise UserError(_("An archived renewal no longer changes."))
        return super().write(vals)

    def _his_teacher_lang(self):
        return his_lang(self.env, self.person_id.sudo().partner_id.lang)

    def _his_mail(self, xmlid):
        if not xmlid:
            return
        template = self.env.ref(f"his_hr_academic.{xmlid}").sudo()
        for renewal in self:
            template.with_context(lang=renewal._his_teacher_lang()).send_mail(renewal.id)

    def _his_log(self, step, decision="done", reason=False):
        self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_today(self):
        # Test hook: a date object only (a text sent over RPC is ignored).
        today = self.env.context.get("his_acad_today")
        return today if isinstance(today, date) else fields.Date.context_today(self)

    def _his_can_answer(self, today=None):
        self.ensure_one()
        today = today or self._his_today()
        return self.state in OPEN_STATES and bool(self.deadline) and today <= self.deadline

    def _his_next_step(self):
        """What the teacher's space shows: {"steps": [(key, done|current|next|missing)], "note": key}.
        Offers and contracts first, the renewal's own state after: they may exist while it still
        waits. No step after a "no" or when the way stops. False: nothing to show any more."""
        self.ensure_one()
        renewal = self.sudo()
        semester = renewal.next_semester_id
        Sheet, mine = self.env["his.acad.sheet"].sudo(), [("person_id", "=", renewal.person_id.id)]
        back = [("state", "in", ("sent", "accepted")), ("semester_id.date_start", ">", semester.date_start)]
        if not semester or Sheet.search_count([*mine, *back], limit=1):
            return False
        mine.append(("semester_id", "=", semester.id))
        offers = Sheet.search(
            [*mine, ("source", "not in", ("flp", "change")), ("replaced_by_id", "=", False)], order="id desc"
        )
        offer = offers.filtered(lambda s: s.state == "sent")[:1] or offers[:1]
        every = self.env["his.acad.contract"].sudo().search(mine)
        order = [state for state, _label in CONTRACT_STATES]
        contracts = every.filtered(lambda c: c.state != "cancelled").sorted(
            lambda c: (order.index(c.state), bool(c.teacher_signed_on))
        )
        if renewal.state not in ("continue", "assigned"):
            # Une ligne FLP ouvre un dossier avant toute decision : tant que l'enseignant n'en sait rien,
            # il n'annonce rien.
            contracts = contracts.filtered(
                lambda c: c.state not in UNSEEN_STATES or c.line_ids.sheet_id.filtered(lambda s: s.source != "flp")
            )
        note = renewal._his_next_note(offer, every, contracts[:1])
        step = NOTE_STEP.get(note)
        if renewal.continue_wish == "no" and note != "offer_sent" and step:
            note = "no" if note == "decision" else "no_confirmed"
        if renewal.continue_wish == "no" or not step:
            return {"steps": [], "note": note}
        keys = [key for key in PATH_STEPS if key != "offer" or offer or not contracts]
        at = keys.index(step) if step in keys else len(keys)
        steps = [(key, "done" if i < at else "current" if i == at else "next") for i, key in enumerate(keys)]
        if at and not renewal.answered_on:
            steps[0] = ("answer", "missing")
        return {"steps": steps, "note": note}

    def _his_next_note(self, offer, every, contract):
        """The sentence, from the offer that counts, every contract of the semester and the least
        advanced one still alive."""
        if offer.state == "sent":
            return "offer_sent"
        if contract.state in SIGNED_STATES:
            return "signed"
        if contract.state == "signing" or (contract.state in ("generated", "convened") and contract.teacher_signed_on):
            return "signed_by_you"
        if contract.state in ("generated", "convened"):
            return "to_sign"
        if contract or (offer.state == "accepted" and not offer.line_ids.contract_id):
            return "contract"
        if self.state in ("ended", "collected", "archived"):
            return "ended"
        if self.state == "form_sent":
            return "answer" if self._his_can_answer() else "no_answer"
        if self.state == "answered":
            return "decision"
        if offer.state == "declined":
            return "declined"
        return "cancelled" if every and offer.state in (False, "accepted") else "offer"

    @api.model
    def _selection_his_acad_grade(self):
        return self.env["his.person"]._fields["rang_academique"]._description_selection(self.env)

    def _his_survey_values(self):
        """What the survey shows: the saved answer, else what HIS already knows of the teacher
        (person record, then the latest academic application) for the profile."""
        self.ensure_one()
        renewal = self.sudo()
        wishes = renewal.wish_ids
        values = {
            "continue_wish": renewal.continue_wish,
            "wishes": wish_dicts(wishes.filtered(lambda w: not w.online))[:MAX_WISHES],
            "online_wishes": wish_dicts(wishes.filtered("online"))[:MAX_ONLINE_WISHES],
            "daypart_ids": renewal.daypart_ids.ids,
            "days_unknown": renewal.days_unknown,
            "weekly_hours": renewal.weekly_hours or "",
            "hours_unknown": renewal.hours_unknown,
            "comment": renewal.comment or "",
            "name_ar": renewal.his_acad_name_ar or "",
            "phone": renewal.his_acad_phone or "",
            "grade": renewal.his_acad_grade,
            "university_id": renewal.his_acad_university_id.id,
            "university_pick": "",
            "university_other": renewal.his_acad_university_other or "",
            "specialization": renewal.his_acad_specialization or "",
            "years_teaching": renewal.his_acad_years_teaching if renewal.his_acad_specialization else "",
            "faculty_id": renewal.faculty_id.id,
            "campus": renewal.his_acad_campus,
            **{key: renewal[field] for key, field in CAMPUS_FIELDS.items()},
            "tool_ids": renewal.his_acad_tool_ids.ids,
        }
        if renewal.answered_at:
            return values
        person = renewal.person_id
        app = (
            self.env["hr.applicant"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [("his_staff_person_id", "=", person.id), ("his_acad_specialization", "!=", False)],
                order="his_acad_form_on desc, id desc",
                limit=1,
            )
        )
        values.update(
            name_ar=person.nom_arabe or app.his_acad_name_ar or "",
            phone=person.phone or "",
            grade=person.rang_academique or app.his_acad_grade,
            specialization=app.his_acad_specialization or person.specialite or "",
            **self._his_home_university(app),
            years_teaching=app.his_acad_years_teaching if app else "",
        )
        return values

    def _his_home_university(self, app):
        """The teacher's own word first (last answered renewal, then application), then HIS's record."""
        person = self.sudo().person_id
        previous = self.sudo().search(
            [("person_id", "=", person.id), ("id", "!=", self.id), ("answered_at", "!=", False)],
            order="answered_at desc",
            limit=1,
        )
        for source in (previous, app):
            if source.his_acad_university_id.active or source.his_acad_university_other:
                return {
                    "university_id": source.his_acad_university_id.filtered("active").id,
                    "university_other": source.his_acad_university_other or "",
                }
        return {"university_id": person.his_acad_university_id.filtered("active").id, "university_other": ""}

    def _his_sheet_row(self):
        """The answer as a row of the Faculty Affairs renewal tab (365 cells)."""
        self.ensure_one()
        return renewal_row(self)

    def _his_portal_answer(self, values, today=None):
        """10.1: the teacher's answer from the portal (called in sudo by the controller after the
        ownership check). Returns the errors; nothing is stored when there is one."""
        self.ensure_one()
        if not self._his_can_answer(today):
            return [_("The survey is closed.")]
        errors = []
        if (
            self._his_acad_profile_errors(values)
            or not (values.get("phone") or "").strip()
            or values.get("grade") not in dict(self._selection_his_acad_grade())
        ):
            errors.append(
                _(
                    "Answer every question of your profile (name in Arabic, phone, rank, university, specialization, years of teaching)."
                )
            )
        wish = values.get("continue_wish")
        if wish not in ("yes", "no"):
            errors.append(_("Say whether you wish to continue."))
        faculty = self._his_acad_active("his.faculty", [values.get("faculty_id") or 0])
        if wish == "yes" and not faculty:
            errors.append(_("Choose the department you wish to teach in."))
        if wish == "yes" and self._his_acad_campus_error(values):
            errors.append(_("Answer every question of the Campus+ part, or say that you are not interested."))
        hours = int(values.get("weekly_hours") or 0)
        hours_unknown = wish == "yes" and bool(values.get("hours_unknown"))
        wishes = self.env["his.acad.wish"]._his_clean(values.get("wishes"), MAX_WISHES) if wish == "yes" else []
        if wishes is None:
            errors.append(_("Choose one to %s different modules and answer the questions under each.", MAX_WISHES))
        if wish == "yes" and not hours_unknown and not 0 < hours <= MAX_WEEKLY_HOURS:
            errors.append(
                _("Give the weekly hours you can teach (1 to %s), or tick that you can't say yet.", MAX_WEEKLY_HOURS)
            )
        if errors:
            return errors
        before = self.sudo().answered_at and self._his_survey_values()
        dayparts = self.env["his.acad.daypart"].sudo().browse(values.get("daypart_ids") or []).exists()
        # Un « non » ne garde ni module ni Campus+ (revue 7.3 I2) : seul le profil reste.
        campus_vals, online = self._his_acad_campus_vals(values if wish == "yes" else {"campus": False})
        self.sudo().write(
            {
                "continue_wish": wish,
                **self._his_acad_profile_vals(values),
                "his_acad_phone": values["phone"].strip()[:40],
                "his_acad_grade": values["grade"],
                "faculty_id": faculty.id if wish == "yes" else False,
                **campus_vals,
                "wish_ids": [(5, 0, 0), *wishes, *online],
                "daypart_ids": [(6, 0, dayparts.ids)],
                "days_unknown": bool(values.get("days_unknown")),
                "weekly_hours": hours if wish == "yes" and not hours_unknown else 0,
                "hours_unknown": hours_unknown,
                "comment": (values.get("comment") or "")[:2000] or False,
                "answered_on": today or self._his_today(),
                "answered_at": fields.Datetime.now(),
                "state": "answered",
            }
        )
        # Un agent des Affaires professorales qui enseigne repond pour lui-meme.
        filled_in = self.env.user.has_group("his_hr_academic.group_acad_hr") and not (
            self.sudo().person_id & own_persons(self.env)
        )
        self.sudo()._his_log("Survey answered", reason=filled_in and _("Filled in by Faculty Affairs for the teacher"))
        self.env["his.acad.sheet.row"]._his_queue(self.sudo())
        # Un double clic renvoie la meme reponse : un seul message.
        if self._his_survey_values() != before:
            self._his_confirm_answer(filled_in)
        return []

    def _his_confirm_answer(self, filled_in):
        """The mail that confirms the answer, through the queue. A mail problem never loses the answer."""
        self.ensure_one()
        if not self.sudo().person_id.email:
            return
        self.env.cr.flush()  # an error of the answer itself (tracking included) is not a mail problem
        renewal = self.sudo().with_context(his_filled_in=filled_in)
        try:
            with self.env.cr.savepoint():
                template = renewal.env.ref("his_hr_academic.mail_template_acad_renewal_received")
                if not template._render_field("email_from", self.ids)[self.id]:
                    _logger.warning("Renewal %s: no sender address, the answer is not confirmed by mail", self.id)
                    return
                renewal._his_mail("mail_template_acad_renewal_received")
                # La file ne se vide qu'une fois par heure.
                renewal.env.ref("mail.ir_cron_mail_scheduler_action")._trigger()
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise  # Odoo replays the request
        except Exception:  # pylint: disable=broad-exception-caught
            _logger.exception("Renewal %s: the answer is stored but its confirmation mail failed", self.id)

    def action_his_answer_for(self):
        """The teacher answered on paper or by phone: Faculty Affairs open the teacher's own form."""
        check_group(self.env, "hr")
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": f"/my/teaching/renewal/{self.id}", "target": "new"}

    # --- 10.2 / 11.1 : decision du responsable pedagogique (R7-6) -------------------------

    def _his_reason_check(self, method):
        check_group(self.env, "pedagogy")

    def _his_check_decidable(self):
        """From an answer, or from no answer once the deadline is past (R7-6)."""
        for renewal in self:
            late = renewal.deadline and renewal._his_today() > renewal.deadline
            if not (renewal.state == "answered" or (renewal.state == "form_sent" and late)):
                raise UserError(_("Decide once the teacher has answered, or once the deadline is past."))

    def _his_decide(self, state, step, decision, reason=False, mail=None, vals=None):
        check_group(self.env, "pedagogy")
        self._his_check_decidable()
        self._his_log(step, decision=decision, reason=reason)
        self.sudo().write({"state": state, **(vals or {})})
        self._his_mail(mail)

    def action_his_continue(self):
        self._his_decide("continue", "Continuation decided", "approved", mail="mail_template_acad_renewal_continue")
        return True

    def action_his_continue_conditional(self, reason=False):
        reason = (reason or "").strip()
        if not reason:
            raise UserError(_("Write the condition of the continuation."))
        self._his_decide(
            "continue",
            "Continuation decided",
            "approved",
            reason=reason,
            mail="mail_template_acad_renewal_conditional",
            vals={"condition": reason},
        )
        return True

    def action_his_end(self, reason=False):
        self._his_decide(
            "ended", "Collaboration ended", "rejected", reason=reason, mail="mail_template_acad_renewal_end"
        )
        # Staff who teach keep their badge and access: only a vacataire leaves HIS (review 7.5 I1).
        self.employee_id.sudo().filtered("his_is_vacataire")._his_badge_disable_request()
        return True

    # --- 11.1 : fin de collaboration (R7-9) ------------------------------------------------

    def _his_check_state(self, *states):
        if self.filtered(lambda r: r.state not in states):
            raise UserError(_("This renewal is not at the right step for this action."))

    def action_his_collect(self):
        """11.1: the teacher's file and contracts are back with Faculty Affairs."""
        check_group(self.env, "hr")
        self._his_check_state("ended")
        self._his_log("File collected")
        self.sudo().state = "collected"
        return True

    def action_his_archive(self):
        """11.1: archived once IT has disabled the badge, with the box the paper file is in."""
        check_group(self.env, "hr")
        self._his_check_state("collected")
        for renewal in self.sudo():
            if not (renewal.archive_box or "").strip():
                raise UserError(_("Write the archive box of %s first.", renewal.person_id.name))
            employee = renewal.employee_id
            # Staff who teach keep their badge (final review I2): only a vacataire's must be off.
            if employee.his_is_vacataire and employee.his_badge_state not in (False, "none", "disabled"):
                raise UserError(_("IT has not disabled the badge of %s yet.", renewal.person_id.name))
        for renewal in self:
            renewal._his_log("File archived", reason=renewal.sudo().archive_box)
        self.sudo().state = "archived"
        return True

    def action_open_continue_conditional(self):
        return self._his_open_reason("action_his_continue_conditional", _("Continue with a Condition"))

    def action_open_end(self):
        return self._his_open_reason("action_his_end", _("End the Collaboration"))

    def action_his_assign(self, modules):
        """10.2 (R7-8): a draft teaching sheet of the next semester with the chosen modules; a
        line takes group, mode and hours from the next semester's course of the module when
        there is exactly one, else the module's hours."""
        check_group(self.env, "pedagogy")
        self.ensure_one()
        if self.state != "continue":
            raise UserError(_("Assign modules once the continuation is decided."))
        if not modules:
            raise UserError(_("Choose at least one module."))
        Course = self.env["his.academic.course"].sudo()
        lines = []
        for module in modules:
            course = Course.search([("semester_id", "=", self.next_semester_id.id), ("module_id", "=", module.id)])
            vals = {"module_id": module.id, "weeks": module.weeks}
            if len(course) == 1:
                vals.update(
                    group_id=course.group_id.id,
                    mode=course.mode,
                    hours_lecture=course.hours_lecture,
                    hours_td=course.hours_td,
                    hours_tp=course.hours_tp,
                )
            else:
                vals.update(hours_lecture=module.hours_lecture, hours_td=module.hours_td, hours_tp=module.hours_tp)
            lines.append((0, 0, vals))
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": self.person_id.id,
                    "semester_id": self.next_semester_id.id,
                    "source": "renewal",
                    "line_ids": lines,
                }
            )
        )
        self._his_log("Modules assigned", reason=sheet.name)
        self.sudo().write({"state": "assigned", "sheet_id": sheet.id})
        return {"type": "ir.actions.act_window", "res_model": "his.acad.sheet", "res_id": sheet.id, "view_mode": "form"}

    def action_open_assign(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Assign Modules"),
            "res_model": "his.acad.renewal.assign.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_renewal_id": self.id, "default_module_ids": self.wish_ids.module_id.ids},
        }

    # --- reminder button (his.acad.remind.mixin) --------------------------------------------

    def _his_remind_ready(self):
        return self.state == "form_sent" and self._his_can_answer()

    def _his_remind_send(self):
        self._his_mail("mail_template_acad_renewal_reminder")

    def action_his_remind(self):
        closed = self.filtered(lambda renewal: renewal.state == "form_sent" and not renewal._his_can_answer())
        if closed and closed == self:
            raise UserError(_("The survey is closed: set a later renewal deadline on the semester first."))
        return super().action_his_remind()

    @api.model
    def _cron_his_acad_renewal_reminders(self, today=None):
        """R7-5: one reminder, three days before the deadline, to teachers who have not answered."""
        today = today or fields.Date.today()
        renewals = self.sudo().search([("state", "=", "form_sent"), ("reminded", "=", False)])
        due = renewals.filtered(
            lambda r: r.deadline and r.deadline - timedelta(days=REMINDER_DAYS) <= today <= r.deadline
        )
        due._his_mail("mail_template_acad_renewal_reminder")
        due.write({"reminded": True})
