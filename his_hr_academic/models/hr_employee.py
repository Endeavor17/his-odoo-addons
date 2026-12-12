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

    def _his_badge_request(self):
        for employee in self.sudo().filtered(lambda e: e.his_badge_state == "none"):
            employee.his_badge_state = "requested"
            it = employee.company_id._his_hr_user("it")
            employee.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=it.id,
                summary=it._his_lang_env()._("Make the badge of %s (photo accepted)", employee.name),
            )

    def action_his_badge_ready(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_it")):
            raise AccessError(_("IT makes the badges."))
        for employee in self.sudo():
            if employee.his_badge_state != "requested":
                raise UserError(_("This badge was not requested."))
            employee.his_badge_state = "ready"
            employee.activity_ids.filtered(lambda a: a.user_id == self.env.user).action_feedback()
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
