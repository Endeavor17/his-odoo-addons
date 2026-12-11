import base64
import io
import zipfile

from odoo import fields, models
from odoo.exceptions import UserError

MAX_SIZE = 10 * 1024 * 1024
ODT_MIMETYPE = b"application/vnd.oasis.opendocument.text"


class HisTemplateUpload(models.TransientModel):
    _name = "his.template.upload"
    _description = "Upload a document template"

    report_id = fields.Many2one(
        "ir.actions.report", string="Document", required=True, ondelete="cascade", domain=[("report_type", "=", "py3o")]
    )
    file = fields.Binary(string="Template (.odt)")
    filename = fields.Char()

    def _his_check_odt(self, data):
        if not data:
            raise UserError(self.env._("Choose a file to upload."))
        if len(data) > MAX_SIZE:
            raise UserError(self.env._("The file is larger than 10 MB."))
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as odt:
                valid = odt.read("mimetype").strip() == ODT_MIMETYPE and "content.xml" in odt.namelist()
        except (zipfile.BadZipFile, KeyError):
            valid = False
        if not valid:
            raise UserError(
                self.env._(
                    "This file is not a LibreOffice Writer document (.odt). A Word file (.docx) carries no "
                    "template fields: open it in LibreOffice Writer, add the fields and save it as .odt."
                )
            )

    def action_upload(self):
        self.ensure_one()
        report = self.report_id
        report._his_check_designer()
        self._his_check_odt(base64.b64decode(self.file or b""))
        # sudo apres le controle du groupe : la regle globale bloque toute ecriture directe.
        template = (
            self.env["py3o.template"]
            .sudo()
            .create({"name": report.name, "filetype": "odt", "py3o_template_data": self.file})
        )
        report.sudo()._his_set_template(template)
        return {"type": "ir.actions.act_window_close"}
