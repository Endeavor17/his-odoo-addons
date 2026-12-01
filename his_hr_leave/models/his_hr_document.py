from odoo import fields, models


class HisHrDocument(models.Model):
    _inherit = "his.hr.document"

    leave_id = fields.Many2one("hr.leave", string="Time Off", ondelete="set null", index="btree_not_null")
