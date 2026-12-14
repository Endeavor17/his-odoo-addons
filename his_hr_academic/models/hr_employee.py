from markupsafe import Markup
from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

BADGE_GROUPS = "his_hr_academic.group_acad_hr,his_hr_dossier.group_hr_it,hr.group_hr_user"


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # Badge of a teacher (2.5-2.8, R5-13): IT makes it, Faculty Affairs hand it over.
    his_badge_state = fields.Selection(
        [
            ("none", "None"),
            ("requested", "Requested"),
            ("ready", "Ready"),
            ("handed", "Handed Over"),
            ("disabled", "Disabled"),
        ],
        string="Badge",
        default="none",
        readonly=True,
        groups=BADGE_GROUPS,
    )

    def _his_sync_contract_deadlines(self):
        # A vacataire's version ends with the semester: not a staff end of contract (no
        # contract review, no notice; final review I1). Their open ones are cancelled.
        vacataire = self.env.ref("his_hr_base.contract_type_dz_vacataire", raise_if_not_found=False)
        teachers = self.sudo().filtered(
            lambda e: e.active and vacataire and e.current_version_id.contract_type_id == vacataire
        )
        res = super(HrEmployee, self - teachers)._his_sync_contract_deadlines()
        if teachers:
            self.env["his.hr.deadline"].sudo().search(
                [
                    ("employee_id", "in", teachers.ids),
                    ("res_model", "=", "hr.employee"),
                    ("kind", "in", ("trial_end", "contract_end")),
                    ("state", "in", ("open", "alerted", "reminded", "escalated")),
                ]
            ).action_cancel()
        return res

    def _his_badge_task(self, summary):
        """IT has no read on hr.employee: the task links the public profile, where Badge Ready and
        Badge Disabled are."""
        for employee in self.sudo():
            it = employee.company_id._his_hr_user("it")
            lang_env = it._his_lang_env()
            employee.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=it.id,
                summary=summary(lang_env, employee.name),
                note=Markup("<a href='/odoo/hr.employee.public/%s'>%s</a>")
                % (employee.id, lang_env._("Open the teacher's profile")),
            )

    def _his_close_badge_tasks(self):
        # Any IT member may press the button: the IT tasks on this teacher are done, whoever
        # they were given to (the provisioning contact, often not the one who made the badge).
        for employee in self.sudo():
            employee.activity_ids.filtered(
                lambda a: a.user_id.has_group("his_hr_dossier.group_hr_it")
            ).action_feedback()

    def _his_badge_request(self):
        # A teacher coming back after an end of collaboration gets a new badge (review 7.5 I2).
        for employee in self.sudo().filtered(lambda e: e.his_badge_state in ("none", "disabled")):
            employee.his_badge_state = "requested"
            employee._his_badge_task(lambda env, name: env._("Make the badge of %s (photo accepted)", name))

    def action_his_badge_ready(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_it")):
            raise AccessError(_("IT makes the badges."))
        for employee in self.sudo():
            if employee.his_badge_state != "requested":
                raise UserError(_("This badge was not requested."))
            employee.his_badge_state = "ready"
            employee._his_close_badge_tasks()
        return True

    def _his_badge_disable_request(self):
        """11.1 (drawio 04 delta 6): end of collaboration, IT disables the badge and the access."""
        self._his_badge_task(lambda env, name: env._("Disable the badge and access of %s (end of collaboration)", name))

    def action_his_badge_disable(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_it")):
            raise AccessError(_("IT disables the badges."))
        for employee in self.sudo():
            if employee.his_badge_state not in ("requested", "ready", "handed"):
                raise UserError(_("There is no badge to disable."))
            employee.his_badge_state = "disabled"
            employee._his_close_badge_tasks()
        return True

    def action_his_badge_handed(self):
        if not (self.env.su or self.env.user.has_group("his_hr_academic.group_acad_hr")):
            raise AccessError(_("Faculty Affairs hand the badge over."))
        for employee in self.sudo():
            if employee.his_badge_state != "ready":
                raise UserError(_("The badge is not ready yet."))
            employee.his_badge_state = "handed"
        return True


class HrEmployeePublic(models.Model):
    """IT has no read on hr.employee: the badge shows and is marked ready on the public profile
    (where Odoo sends them, and where their to-do opens)."""

    _inherit = "hr.employee.public"

    his_badge_state = fields.Selection(
        [
            ("none", "None"),
            ("requested", "Requested"),
            ("ready", "Ready"),
            ("handed", "Handed Over"),
            ("disabled", "Disabled"),
        ],
        string="Badge",
        readonly=True,
    )

    def action_his_badge_ready(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_it")):
            raise AccessError(_("IT makes the badges."))
        return self.env["hr.employee"].browse(self.ids).action_his_badge_ready()

    def action_his_badge_disable(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_it")):
            raise AccessError(_("IT disables the badges."))
        return self.env["hr.employee"].browse(self.ids).action_his_badge_disable()
