from odoo import api, models

FILE_CONTENT = {"raw", "datas", "db_datas", "type", "url"}


class IrDefault(models.Model):
    _inherit = "ir.default"

    @api.model
    def _get_model_defaults(self, model_name, condition=False):
        """Anyone may store a default value for themselves, and it fills what our sudo creates leave out:
        a rate, an accepted offer, a date in the decision log, the content of a file sent to Finance."""
        if model_name.startswith("his.acad."):
            return {}
        values = super()._get_model_defaults(model_name, condition)
        if model_name == "ir.attachment":
            return {name: value for name, value in values.items() if name not in FILE_CONTENT}
        return values
