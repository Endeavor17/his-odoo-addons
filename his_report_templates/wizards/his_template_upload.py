import base64
import html
import io
import re
import zipfile

from odoo import api, fields, models
from odoo.exceptions import UserError

MAX_SIZE = 10 * 1024 * 1024
ODT_MIMETYPE = b"application/vnd.oasis.opendocument.text"
# Ce qui fait un modele py3o : les champs utilisateur py3o.* et les boucles py3o://.
FIELD_RE = re.compile(rb'text:name="(py3o\.[^"]+)"')
LOOP_RE = re.compile(rb'xlink:href="(py3o://[^"]+)"')


def py3o_markers(data):
    """Champs et boucles py3o d'un .odt (corps, en-tetes et pieds de page) ; vide si illisible."""
    found = set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as odt:
            for part in ("content.xml", "styles.xml"):
                if part in odt.namelist():
                    xml = odt.read(part)
                    found.update(html.unescape(m.decode()) for m in FIELD_RE.findall(xml) + LOOP_RE.findall(xml))
    except zipfile.BadZipFile:
        pass
    return found


class HisTemplateUpload(models.TransientModel):
    _name = "his.template.upload"
    _description = "Upload a document template"

    report_id = fields.Many2one(
        "ir.actions.report", string="Document", required=True, ondelete="cascade", domain=[("report_type", "=", "py3o")]
    )
    file = fields.Binary(string="Template (.odt)")
    filename = fields.Char()
    missing_markers = fields.Text(compute="_compute_missing_markers")
    confirm_missing = fields.Boolean(string="Remove these fields on purpose")

    @api.depends("file", "report_id")
    def _compute_missing_markers(self):
        for wizard in self:
            missing = set()
            if wizard.file and wizard.report_id.his_template_file:
                current = py3o_markers(base64.b64decode(wizard.report_id.his_template_file))
                missing = current - py3o_markers(base64.b64decode(wizard.file))
            wizard.missing_markers = "\n".join(sorted(missing)) or False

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
        if self.missing_markers and not self.confirm_missing:
            raise UserError(
                self.env._(
                    "These fields or loops of the current template are missing from the new file:\n%s\n\n"
                    "The documents would print without them. Put them back, or tick "
                    '"Remove these fields on purpose".',
                    self.missing_markers,
                )
            )
        # sudo apres le controle du groupe : la regle globale bloque toute ecriture directe.
        template = (
            self.env["py3o.template"]
            .sudo()
            .create({"name": report.name, "filetype": "odt", "py3o_template_data": self.file})
        )
        report.sudo()._his_set_template(template)
        return {"type": "ir.actions.act_window_close"}
