from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .his_acad_need import check_group

# Ce qui pilote la paie et le renouvellement : les Affaires professorales.
STEERING = {
    "renewal_deadline",
    "his_flp_current",
    "his_acad_attendance_tab",
    "his_acad_catalogue_tab",
    "his_acad_renewal_tab",
}


class HisAcademicSemester(models.Model):
    _inherit = "his.academic.semester"

    # R5-6: the semester the FLP sheet's rows belong to (the sheet has no semester column).
    his_flp_current = fields.Boolean(
        string="Receives FLP Rows", copy=False, help="The FLP sheet's rows (Flipped courses) go to this semester."
    )
    _one_flp_semester = models.UniqueIndex("(his_flp_current) WHERE his_flp_current")
    # R6-2: the Registrar tab whose attendance rows belong to this semester (W3).
    his_acad_attendance_tab = fields.Char(
        string="Registrar Attendance Tab",
        copy=False,
        help="Tab name of the Registrar sheet, e.g. FALL 26 I COURSES TRACKING.",
    )
    # Onglet du classeur des Affaires professorales qui recoit les reponses de renouvellement
    # pour ce semestre (W7) ; vide = rien n'est envoye.
    his_acad_renewal_tab = fields.Char(
        string="Renewal Sheet Tab",
        copy=False,
        help="Tab of the Faculty Affairs sheet that receives the renewal answers for this semester, "
        "e.g. SPRING 27 I RENEW ENGAGEMENT (Form).",
    )

    @api.constrains("his_acad_renewal_tab")
    def _check_his_acad_renewal_tab(self):
        # W7 n'ecrit que dans un onglet de renouvellement : une faute de frappe est refusee ici.
        for semester in self.filtered("his_acad_renewal_tab"):
            if not semester.his_acad_renewal_tab.strip().endswith("RENEW ENGAGEMENT (Form)"):
                raise ValidationError(
                    _("The Renewal Sheet Tab must be a renewal tab, ending with 'RENEW ENGAGEMENT (Form)'.")
                )

    his_acad_assignments_ready = fields.Boolean(
        string="Assignments Ready",
        compute="_compute_his_acad_assignments_ready",
        help="Every course offered this semester is on a teaching line.",
    )
    # R7-1: the Faculty Affairs tab whose courses belong to this semester (W2).
    his_acad_catalogue_tab = fields.Char(
        string="Catalogue Tab",
        copy=False,
        help="Tab name of the Faculty Affairs sheet, e.g. SPRING27 I Teachers Final Affiliation.",
    )

    @api.model
    def _his_check_steering(self, fields_set):
        if STEERING & fields_set and not (self.env.su or self.env.user.has_group("base.group_system")):
            check_group(self.env, "hr")

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("his_flp_current") for vals in vals_list):
            self.sudo().search([("his_flp_current", "=", True)]).his_flp_current = False
            self.env.flush_all()
        semesters = super().create(vals_list)
        # Sur le resultat : un default_* du contexte ne passe pas par les valeurs.
        self._his_check_steering({f for f in STEERING if any(semesters.mapped(f))})
        return semesters

    def write(self, vals):
        self._his_check_steering(set(vals))
        if vals.get("his_flp_current"):
            self[-1:]._his_only_flp_semester()
        return super().write(vals)

    def _his_only_flp_semester(self):
        if self:
            others = self.sudo().search([("his_flp_current", "=", True), ("id", "!=", self.id)])
            others.his_flp_current = False
            others.flush_recordset(["his_flp_current"])  # before the new tick, or the index refuses it

    def _his_courses(self):
        return self.env["his.academic.course"].sudo().search([("semester_id", "in", self.ids)])

    def _compute_his_acad_assignments_ready(self):
        courses = self._his_courses()
        for semester in self:
            mine = courses.filtered(lambda c, s=semester: c.semester_id == s)
            semester.his_acad_assignments_ready = bool(mine) and all(mine.mapped("his_acad_covered"))

    def action_his_assignment_table(self):
        """10.2: the semester's courses, the unassigned first."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_academic_base.action_his_academic_course")
        action.update(
            name=_("Assignments: %s", self.display_name),
            domain=[("semester_id", "=", self.id)],
            context={"search_default_unassigned": 1},
        )
        return action

    def action_his_create_uncovered_needs(self):
        """10.2 (R7-8): one draft teaching need per department with its unassigned courses' modules."""
        check_group(self.env, "pedagogy")
        self.ensure_one()
        uncovered = self._his_courses().filtered(lambda c: not c.his_acad_covered)
        # A module already on an OPEN need of the semester is not asked twice (review 7.4 I3); a
        # covered or refused need may concern another group (final review I3).
        asked = (
            self.env["his.acad.need"]
            .sudo()
            .search([("semester_id", "=", self.id), ("state", "in", ("draft", "submitted", "proposed", "validated"))])
            .module_ids
        )
        uncovered = uncovered.filtered(lambda c: c.module_id not in asked)
        if not uncovered:
            raise UserError(_("Every course of this semester is assigned or already on a teaching need."))
        Need = self.env["his.acad.need"]
        needs = Need
        for faculty in uncovered.module_id.faculty_id:
            modules = uncovered.module_id.filtered(lambda m, f=faculty: m.faculty_id == f)
            needs |= Need.create(
                {"semester_id": self.id, "faculty_id": faculty.id, "module_ids": [(6, 0, modules.ids)]}
            )
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_academic.action_his_acad_needs")
        action.update(domain=[("id", "in", needs.ids)])
        return action

    def _his_next_semester(self):
        """R7-5: the first active semester starting after this one ends."""
        self.ensure_one()
        return self.sudo().search([("date_start", ">", self.date_end)], order="date_start", limit=1)

    def action_his_open_renewal(self):
        """10.1 (R7-5): a renewal survey for every teacher of the semester whose contract is signed
        or later (staff who teach too), mailed with the deadline. Pressing again adds only the
        teachers who have none."""
        from .his_acad_renewal import REMINDER_DAYS, TAUGHT_STATES  # import circulaire au chargement

        check_group(self.env, "hr")
        self.ensure_one()
        today = self.env["his.acad.renewal"].with_context(self.env.context)._his_today()
        if not self.renewal_deadline or self.renewal_deadline < today:
            raise UserError(_("Set a renewal deadline that is not past first."))
        nxt = self._his_next_semester()
        if not nxt:
            raise UserError(_("Create the next semester first: the renewal prepares it."))
        # The decision log records the opening: no "created" note in the chatter.
        Renewal = self.env["his.acad.renewal"].sudo().with_context(mail_create_nolog=True)
        contracts = (
            self.env["his.acad.contract"]
            .sudo()
            .search([("semester_id", "=", self.id), ("state", "in", TAUGHT_STATES)], order="id")
        )
        known = Renewal.search([("semester_id", "=", self.id)]).person_id
        new = Renewal
        for person in contracts.person_id - known:
            employee = contracts.filtered(lambda c, p=person: c.person_id == p)[:1].employee_id
            new |= Renewal.create(
                {
                    "person_id": person.id,
                    "employee_id": employee.id,
                    "semester_id": self.id,
                    "next_semester_id": nxt.id,
                }
            )
        for renewal in new:
            renewal.with_env(self.env)._his_log("Renewal survey sent")
        new._his_mail("mail_template_acad_renewal_open")
        if self.renewal_deadline - timedelta(days=REMINDER_DAYS) <= today:
            new.reminded = True  # opened late: the opening mail is the reminder (review 7.3)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": _("%s renewal survey(s) sent.", len(new)),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
