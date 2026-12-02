from odoo import api, fields, models


class HisHrTrainingReason(models.TransientModel):
    """Saisie d'un motif (refus de plan, refus d'exception), puis appel de la
    methode de l'enregistrement d'origine avec ce motif."""

    _name = "his.hr.training.reason"
    _description = "Training Reason"

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    method = fields.Char(required=True)
    reason = fields.Text(required=True)

    @api.model
    def _his_open(self, record, method, title):
        record.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": self._name,
            "view_mode": "form",
            "target": "new",
            "context": {"default_res_model": record._name, "default_res_id": record.id, "default_method": method},
        }

    def action_confirm(self):
        self.ensure_one()
        if self.method not in ("action_refuse", "action_his_refuse"):
            return False
        getattr(self.env[self.res_model].browse(self.res_id), self.method)(self.reason)
        return {"type": "ir.actions.act_window_close"}
