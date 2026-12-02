from odoo import fields, models

DOC_KINDS = [
    ("proforma", "Proforma"),
    ("technical_sheet", "Technical Sheet"),
    ("trainer_cv", "Trainer CV"),
    ("approval", "State Approval"),
    ("other", "Other"),
]


class HisHrTrainingDocument(models.Model):
    """Piece du dossier de formation (W2-07 Δ4, Δ11)."""

    _name = "his.hr.training.document"
    _description = "Training Document"
    _order = "event_id, kind, id"

    event_id = fields.Many2one("event.event", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(DOC_KINDS, required=True, default="other")
    file = fields.Binary(attachment=True, required=True)
    file_name = fields.Char()
