from odoo import fields, models


class HrResumeLine(models.Model):
    _inherit = "hr.resume.line"

    his_certificate_doc_id = fields.Many2one(
        "his.hr.document", string="Training Certificate", readonly=True, groups="hr.group_hr_user"
    )
