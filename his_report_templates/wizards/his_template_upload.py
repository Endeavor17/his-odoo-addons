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

from ..letterhead import letterhead_names

MAX_SIZE = 10 * 1024 * 1024
ODT_MIMETYPE = b"application/vnd.oasis.opendocument.text"
# Zip chiffre, tronque, corrompu ou compresse autrement.
ZIP_ERRORS = (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, ValueError, OSError, zlib.error)
# Ce qui fait un modele py3o : les champs utilisateur py3o.* UTILISES (pas leur declaration,
# que LibreOffice garde apres la suppression du dernier usage) et les boucles py3o://.
FIELD_RE = re.compile(rb'<text:user-field-get\b[^>]*?\btext:name="(py3o\.[^"]+)"')
LOOP_RE = re.compile(rb'xlink:href="(py3o://[^"]+)"')
MAX_XML = 50 * 1024 * 1024
EMPTY_FIELD_RE = re.compile(
    rb'(<text:user-field-decl\b[^>]*?\boffice:string-value=")("[^>]*?\btext:name="py3o\.([^"]+)")'
)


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
    except ZIP_ERRORS:
        return Counter()
    return found


def prepare_for_editor(data):
    """The .odt ready for the online editor, printing exactly the same.

    - Each empty py3o field shows its name, like [teacher_name]: the editor displays the declared
      value, so an empty one is invisible and easily deleted. py3o reads only the name and type.
    - Alignments "start" / "end" become "left" / "right". The server's LibreOffice (24.2) reads
      them that way even in a right-to-left paragraph, newer ones (the editor) the other way round:
      Arabic titles would jump to the left on screen, and "correcting" them would break the print.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            part = src.read(info)
            if info.filename in ("content.xml", "styles.xml"):
                part = EMPTY_FIELD_RE.sub(
                    lambda m: m[1] + b"[" + m[3].removeprefix(b"objects.") + b"]" + m[2],
                    part,
                )
                part = part.replace(b'fo:text-align="start"', b'fo:text-align="left"')
                part = part.replace(b'fo:text-align="end"', b'fo:text-align="right"')
            dst.writestr(info, part)
    return out.getvalue()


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
    # Application d'un brouillon de l'editeur : memes controles, plus un PDF d'essai.
    draft_id = fields.Many2one("his.template.draft", ondelete="cascade")
    report_model = fields.Char(related="report_id.model")
    test_res_id = fields.Many2oneReference(string="Test on", model_field="report_model")
    test_pdf = fields.Binary(string="Test PDF", readonly=True)
    live_changed = fields.Boolean(compute="_compute_live_changed")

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

    @api.depends("draft_id", "report_id")
    def _compute_live_changed(self):
        # Le fichier lui-meme, pas le journal : une mise a jour du module peut changer le modele livre.
        for wizard in self:
            source = wizard.draft_id.source_checksum
            wizard.live_changed = bool(source) and source != wizard.report_id._his_template_checksum()

    @api.onchange("test_res_id")
    def _onchange_test_res_id(self):
        self.test_pdf = False

    def _his_check_odt(self, data):
        if not data:
            raise UserError(self.env._("Choose a file to upload."))
        if len(data) > MAX_SIZE:
            raise UserError(self.env._("The file is larger than 10 MB."))
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as odt:
                valid = (
                    odt.getinfo("mimetype").file_size < 100
                    and odt.read("mimetype").strip() == ODT_MIMETYPE
                    and "content.xml" in odt.namelist()
                )
        except (KeyError, *ZIP_ERRORS):
            valid = False
        if not valid:
            raise UserError(
                self.env._(
                    "This file is not a LibreOffice Writer document (.odt). A Word file (.docx) carries no "
                    "template fields: open it in LibreOffice Writer, add the fields and save it as .odt."
                )
            )

    def _his_open_draft_form(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Apply the draft"),
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("his_report_templates.his_template_apply_view_form").id, "form")],
            "target": "new",
        }

    def _his_test_render(self):
        """The PDF of the chosen record with this file, with the designer's own rights."""
        if not self.test_res_id:
            raise UserError(self.env._("Choose a record to test the template on."))
        return self.env["ir.actions.report"]._his_render_py3o_as(
            self.report_id, [self.test_res_id], "pdf", template_data=self.file
        )

    def action_test(self):
        self.ensure_one()
        wizard = self.with_context(bin_size=False)
        wizard.report_id._his_check_designer()
        wizard.test_pdf = base64.b64encode(wizard._his_test_render())
        return self._his_open_draft_form()

    def action_discard_draft(self):
        self.ensure_one()
        self.report_id._his_check_designer()
        self.draft_id.sudo().unlink()
        return {"type": "ir.actions.act_window_close", "infos": {"draftClosed": True}}

    def action_upload(self):
        self.ensure_one()
        # Le contenu du fichier, pas sa taille (le formulaire peut passer bin_size).
        wizard = self.with_context(bin_size=False)
        report = wizard.report_id
        draft = wizard.draft_id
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
        if report.his_company_letterhead and wizard.report_id.his_template_file:
            lost = letterhead_names(base64.b64decode(wizard.report_id.his_template_file)) - letterhead_names(
                base64.b64decode(wizard.file)
            )
            if lost:
                raise UserError(
                    self.env._(
                        "This document prints on the company's letterhead, and the new file lost the page "
                        "background picture %s. Keep the page styles and their background pictures of the current "
                        "template (lh_first: first page, lh_next: next pages).",
                        ", ".join(sorted(lost)),
                    )
                )
        if draft:
            if draft.report_id != report or draft.file != wizard.file:
                raise UserError(self.env._("The draft was saved again since you opened this window. Open it again."))
            wizard._his_test_render()
        # sudo apres le controle du groupe : la regle globale bloque toute ecriture directe.
        template = (
            self.env["py3o.template"]
            .sudo()
            .create({"name": report.name, "filetype": "odt", "py3o_template_data": wizard.file})
        )
        report.sudo()._his_set_template(template, "apply" if draft else "upload", wizard.missing_markers)
        draft.sudo().unlink()
        return {"type": "ir.actions.act_window_close", "infos": {"draftClosed": True}}
