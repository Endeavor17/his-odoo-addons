from odoo import fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    # groups= : stock.lot peut etre lu par la caisse ; un simple utilisateur POS
    # ne doit pas buter sur un champ vers hr.employee.
    his_holder_employee_id = fields.Many2one(
        "hr.employee",
        string="Held by",
        index="btree_not_null",
        groups="hr.group_hr_user,stock.group_stock_manager",
        help="The employee this asset was handed over to. Listed on their departure checklist.",
    )
