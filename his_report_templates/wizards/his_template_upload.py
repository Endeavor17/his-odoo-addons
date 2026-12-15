import base64
import html
import io
import re
import zipfile
import zlib
from collections import Counter
from urllib.parse import unquote

from odoo import api, fields, models
from odoo.exceptions import UserError

MAX_SIZE = 10 * 1024 * 1024
ODT_MIMETYPE = b"application/vnd.oasis.opendocument.text"
# Ce qui fait un modele py3o : les champs utilisateur py3o.* UTILISES (pas leur declaration,
# que LibreOffice garde apres la suppression du dernier usage) et les boucles py3o://.
FIELD_RE = re.compile(rb'<text:user-field-get\b[^>]*?\btext:name="(py3o\.[^"]+)"')
LOOP_RE = re.compile(rb'xlink:href="(py3o://[^"]+)"')
MAX_XML = 50 * 1024 * 1024


def py3o_markers(data):
    """Champs et boucles py3o d'un .odt (corps, en-tetes et pieds), avec leur nombre d'usages.

    LibreOffice reecrit une boucle en %22 a l'enregistrement : la forme est normalisee.
    Fichier illisible = aucun marqueur (le controle de format refuse le fichier ensuite)."""
    found = Counter()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as odt:
            for info in odt.infolist():
                if info.filename in ("content.xml", "styles.xml") and info.file_size <= MAX_XML:
                    xml = odt.read(info)
                    for raw in FIELD_RE.findall(xml) + LOOP_RE.findall(xml):
                        found[unquote(html.unescape(raw.decode(errors="replace")))] += 1
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, ValueError, OSError, zlib.error):
        # Zip chiffre, tronque ou corrompu : pas de marqueur.
        return Counter()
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
            # bin_size=False : a l'enregistrement du formulaire, Odoo relit les binaires en taille
            # (« 2.65 Kb ») et non en contenu.
            wizard = wizard.with_context(bin_size=False)
            missing = Counter()
            current_file = wizard.report_id.his_template_file
            if wizard.file and current_file:
                missing = py3o_markers(base64.b64decode(current_file)) - py3o_markers(base64.b64decode(wizard.file))
            wizard.missing_markers = "\n".join(sorted(missing)) or False

    @api.onchange("file")
    def _onchange_file_reset_confirm(self):
        # Une confirmation vaut pour un fichier, pas pour le suivant.
        self.confirm_missing = False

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
        # Le contenu du fichier, pas sa taille (le formulaire peut passer bin_size).
        wizard = self.with_context(bin_size=False)
        report = wizard.report_id
        report._his_check_designer()
        wizard._his_check_odt(base64.b64decode(wizard.file or b""))
        if wizard.missing_markers and not wizard.confirm_missing:
            raise UserError(
                self.env._(
                    "These fields or loops of the current template are missing from the new file:\n%s\n\n"
                    "The documents would print without them. Put them back, or tick "
                    '"Remove these fields on purpose".',
                    wizard.missing_markers,
                )
            )
        # sudo apres le controle du groupe : la regle globale bloque toute ecriture directe.
        template = (
            self.env["py3o.template"]
            .sudo()
            .create({"name": report.name, "filetype": "odt", "py3o_template_data": wizard.file})
        )
        report.sudo()._his_set_template(template)
        return {"type": "ir.actions.act_window_close"}
