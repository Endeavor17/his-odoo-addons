from odoo import api, models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    @api.model_create_multi
    def create(self, vals_list):
        attachments = super().create(vals_list)
        attachments._his_move_leave_certificates()
        return attachments

    def write(self, vals):
        res = super().write(vals)
        # Le widget d'envoi cree la piece sans conge, puis la rattache (res_id).
        if {"res_model", "res_id"} & vals.keys():
            self._his_move_leave_certificates()
        return res

    def _his_move_leave_certificates(self):
        ids = {a.res_id for a in self.sudo() if a.res_model == "hr.leave" and a.res_id and not a.res_field}
        if ids:
            self.env["hr.leave"].sudo().browse(list(ids)).exists()._his_move_certificates()
