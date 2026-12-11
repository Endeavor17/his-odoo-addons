from odoo import fields, models


class HrJob(models.Model):
    _inherit = "hr.job"

    his_academic = fields.Boolean(
        string="Academic Recruitment", help="Teaching call: applicants follow the academic track (process 01)."
    )
