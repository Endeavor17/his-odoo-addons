from odoo import fields, models


class HisHrDeadline(models.Model):
    _inherit = "his.hr.deadline"

    kind = fields.Selection(
        selection_add=[
            ("work_accident", "Work Accident Declaration"),
            ("return_visit", "Return-to-Work Visit"),
        ],
        ondelete={"work_accident": "cascade", "return_visit": "cascade"},
    )
