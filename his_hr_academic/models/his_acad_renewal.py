from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

from .hr_applicant import MAX_WISHES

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
REMINDER_DAYS = 3
MAX_WEEKLY_HOURS = 40
# Faculty Affairs write only the archive box; everything else changes through the buttons (sudo).
RENEWAL_HR_FIELDS = {"archive_box"}


class HisAcadRenewal(models.Model):
    """10.1-11.1 (spec 8.4): the end-of-semester renewal of one teacher: survey in the teacher
    portal, the programme head's decision, the next semester's modules or the end of the
    collaboration."""

    _name = "his.acad.renewal"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teacher Renewal"
    _order = "id desc"

    name = fields.Char(compute="_compute_name")
    person_id = fields.Many2one("his.person", string="Teacher", required=True, readonly=True, index=True)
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
    comment = fields.Text(readonly=True)
    answered_on = fields.Date(readonly=True)
    reminded = fields.Boolean(readonly=True, copy=False)
    condition = fields.Text(string="Condition", readonly=True, help="Condition of a conditional continuation.")
    archive_box = fields.Char(string="Archive Box", help="Where the paper file is kept.")
    sheet_id = fields.Many2one("his.acad.sheet", string="Next Teaching Sheet", readonly=True)
    remark_ids = fields.Many2many("his.acad.remark", compute="_compute_remark_ids", string="Remarks")

    _person_semester_unique = models.Constraint(
        "UNIQUE(person_id, semester_id)", "This teacher already has a renewal for this semester."
    )

    @api.depends("person_id", "semester_id")
    def _compute_name(self):
        # Names only, in sudo: Faculty Affairs and programme heads have no read on persons.
        for renewal in self:
            renewal.name = f"{renewal.person_id.sudo().name or ''} · {renewal.semester_id.display_name or ''}"

    @api.depends("person_id")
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
        return super().write(vals)

    def _his_teacher_lang(self):
        return his_lang(self.env, self.person_id.sudo().partner_id.lang)

    def _his_mail(self, xmlid):
        template = self.env.ref(f"his_hr_academic.{xmlid}").sudo()
        for renewal in self:
            template.with_context(lang=renewal._his_teacher_lang()).send_mail(renewal.id)

    def _his_log(self, step, decision="done", reason=False):
        self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_can_answer(self, today=None):
        self.ensure_one()
        today = today or fields.Date.context_today(self)
        return self.state in OPEN_STATES and bool(self.deadline) and today <= self.deadline

    def _his_portal_answer(self, values, today=None):
        """10.1: the teacher's answer from the portal (called in sudo by the controller after the
        ownership check). Returns the errors; nothing is stored when there is one."""
        self.ensure_one()
        if not self._his_can_answer(today):
            return [_("The survey is closed.")]
        errors = []
        wish = values.get("continue_wish")
        if wish not in ("yes", "no"):
            errors.append(_("Say whether you wish to continue."))
        modules = []
        for module_id in values.get("module_ids") or []:
            if module_id not in modules:
                modules.append(module_id)
        modules = self.env["his.academic.module"].sudo().browse(modules[:MAX_WISHES]).exists().filtered("active")
        hours = int(values.get("weekly_hours") or 0)
        if wish == "yes" and not modules:
            errors.append(_("Choose at least one module."))
        if wish == "yes" and not 0 < hours <= MAX_WEEKLY_HOURS:
            errors.append(_("Give the weekly hours you can teach (1 to %s).", MAX_WEEKLY_HOURS))
        if errors:
            return errors
        dayparts = self.env["his.acad.daypart"].sudo().browse(values.get("daypart_ids") or []).exists()
        self.sudo().write(
            {
                "continue_wish": wish,
                "wish_ids": [(5, 0, 0)]
                + [(0, 0, {"sequence": rank, "module_id": m.id}) for rank, m in enumerate(modules, 1)],
                "daypart_ids": [(6, 0, dayparts.ids)],
                "weekly_hours": hours if wish == "yes" else 0,
                "comment": (values.get("comment") or "")[:2000] or False,
                "answered_on": today or fields.Date.context_today(self),
                "state": "answered",
            }
        )
        self.sudo()._his_log("Survey answered")
        return []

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
