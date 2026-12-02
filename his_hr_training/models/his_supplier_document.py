from odoo import fields, models


class HisSupplierDocument(models.Model):
    _inherit = "his.supplier.document"

    doc_type = fields.Selection(
        selection_add=[("training_approval", "State Training Approval")],
        ondelete={"training_approval": "cascade"},
    )
