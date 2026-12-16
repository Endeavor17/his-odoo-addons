from odoo import _, models
from odoo.exceptions import AccessError


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def _his_check_pay_files(self):
        """The table and the pieces of a pay run stay what Odoo produced: whoever writes on the run may
        otherwise replace the content of its attachments."""
        ids = self.sudo().filtered(lambda a: a.res_model == "his.acad.pay.run").ids
        if self.env.su or not ids:
            return
        if (
            self.env["his.acad.pay.run"]
            .sudo()
            .search_count(
                ["|", "|", ("table_pdf_id", "in", ids), ("table_xlsx_id", "in", ids), ("piece_ids", "in", ids)],
                limit=1,
            )
        ):
            raise AccessError(_("This file is the one sent to Finance: it is not changed or removed."))

    def write(self, vals):
        self._his_check_pay_files()
        return super().write(vals)

    def _delete_and_notify(self, message=None):
        # The chatter's bin deletes in sudo, for the user who clicked.
        self.sudo(False)._his_check_pay_files()
        return super()._delete_and_notify(message)

    def unlink(self):
        self._his_check_pay_files()
        return super().unlink()
