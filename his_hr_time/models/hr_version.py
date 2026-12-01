from odoo import fields, models


class HrVersion(models.Model):
    _inherit = "hr.version"

    his_time_tracked = fields.Boolean(
        string="Time Tracked",
        default=True,
        groups="hr.group_hr_user",
        help="Turnstile punches are matched against the working schedule. Switch off when the "
        "schedule does not reflect the real presence (hourly-paid teachers).",
    )
    ruleset_id = fields.Many2one(
        default=lambda self: (
            self.env.ref("his_hr_time.ruleset_dz", raise_if_not_found=False)
            or self.env.ref("hr_attendance.hr_attendance_default_ruleset", raise_if_not_found=False)
        )
    )
