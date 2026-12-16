# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models
from odoo.addons.his_hr_academic.models.his_acad_pay import PAY_LINE_GROUPS

READERS = PAY_LINE_GROUPS + ",his_control.group_controller"


class HisAcadPayLine(models.Model):
    _inherit = "his.acad.pay.line"

    progress = fields.Float(groups=READERS)
    absences = fields.Integer(groups=READERS)
    hours_due = fields.Float(groups=READERS)
    hours_deducted = fields.Float(groups=READERS)
    hourly_rate = fields.Float(groups=READERS)
    amount = fields.Float(groups=READERS)
