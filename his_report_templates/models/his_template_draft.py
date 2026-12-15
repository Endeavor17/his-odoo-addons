import base64
import logging
from datetime import datetime, timedelta
from urllib.parse import quote, urlsplit

import requests
from lxml import etree
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import hash_sign, verify_hash_signed

_logger = logging.getLogger(__name__)

DESIGNER = "his_report_templates.group_template_designer"
# Adresse publique de Collabora CODE, posee par serveur. Vide = pas d'edition dans le navigateur.
URL_PARAM = "his_report_templates.collabora_url"
EDITOR_SCOPE = "his_template_editor"
TOKEN_LIFE = timedelta(hours=1)


class HisTemplateDraft(models.Model):
    """The file a designer edits in the browser. Nothing prints it: only Apply (the upload
    wizard, with its checks and a test render) makes it the template in use."""

    _name = "his.template.draft"
    _description = "Document Template Draft"
    _rec_name = "report_id"

    report_id = fields.Many2one("ir.actions.report", string="Document", required=True, ondelete="cascade")
    file = fields.Binary(required=True)
    source_checksum = fields.Char(help="The template in use when the draft was started, to warn if it changed since.")

    _report_unique = models.Constraint("UNIQUE(report_id)", "This document already has a draft.")

    def unlink(self):
        # La cascade SQL laisserait les pieces jointes des assistants (dont le PDF d'essai, un vrai
        # contrat) sans proprietaire dans le filestore : l'ORM les supprime avec eux.
        self.env["his.template.upload"].sudo().search([("draft_id", "in", self.ids)]).unlink()
        return super().unlink()

    # -- Jeton WOPI : un brouillon, un utilisateur, une heure --------------------------------

    def _his_access_token(self):
        """Return (token, expiry in ms since the epoch) for the current user."""
        self.ensure_one()
        expires = datetime.now() + TOKEN_LIFE
        token = hash_sign(self.sudo().env, EDITOR_SCOPE, [self.id, self.env.uid], expiration=expires)
        return token, int(expires.timestamp()) * 1000

    @api.model
    def _his_from_token(self, draft_id, token):
        """The draft in sudo as the token's user, empty if it is gone; None if the token is refused."""
        try:
            values = verify_hash_signed(self.sudo().env, EDITOR_SCOPE, token or "")
        except ValueError:  # base64, version ou texte illisible
            return None
        if not values or values[0] != draft_id:
            return None
        user = self.env["res.users"].sudo().browse(values[1]).exists()
        # A chaque appel : retirer le groupe ou archiver le compte coupe un editeur ouvert.
        if not user.active or not user.has_group(DESIGNER):
            return None
        return self.with_user(user).sudo().with_context(lang=user.lang).browse(draft_id).exists()

    def _his_save(self, data):
        """PutFile: keep an ODT as the draft (self in sudo, as the token's user)."""
        self.ensure_one()
        self.env["his.template.upload"]._his_check_odt(data)
        self.file = base64.b64encode(data)
        self.flush_recordset()

    # -- Editeur -----------------------------------------------------------------------------

    @api.model
    def _his_editor_url(self):
        """The editor page of Collabora, read from its discovery file."""
        base = (self.env["ir.config_parameter"].sudo().get_param(URL_PARAM) or "").rstrip("/")
        if not base:
            raise UserError(self.env._("Editing in the browser is not set up. Use Download and Upload."))
        try:
            response = requests.get(f"{base}/hosting/discovery", timeout=5)
            response.raise_for_status()
            source = etree.fromstring(response.content).xpath("string(//action[@ext='odt'][@name='edit']/@urlsrc)")
        except (requests.RequestException, etree.XMLSyntaxError):
            _logger.warning("Collabora does not answer at %s", base, exc_info=True)
            source = ""
        if not source:
            raise UserError(
                self.env._(
                    "The online editor does not answer. Use Download and Upload in the meantime; "
                    "a draft already saved is kept."
                )
            )
        # Le chemin seulement : le jeton ne part que vers l'adresse reglee ci-dessus.
        return base + urlsplit(source).path

    def get_editor_session(self):
        """What the editor page needs to open this draft, and to renew its token."""
        self.ensure_one()
        self.env["ir.actions.report"]._his_check_designer()
        if not self.exists():  # applique ou abandonne entre-temps
            raise UserError(self.env._("This document has no draft any more. Refresh the page."))
        wopi_src = quote(f"{self.get_base_url()}/his/wopi/files/{self.id}", safe="")
        lang = (self.env.lang or "en").split("_")[0]
        token, ttl = self._his_access_token()
        return {
            "name": self.report_id.name,
            "url": f"{self._his_editor_url()}?WOPISrc={wopi_src}&lang={lang}",
            "token": token,
            "ttl": ttl,
        }

    def action_apply(self):
        """Open the upload checks on the file as it is now."""
        self.ensure_one()
        self.env["ir.actions.report"]._his_check_designer()
        report = self.report_id
        Model = self.env[report.model]
        record = Model.search([], order="id desc", limit=1) if Model.has_access("read") else Model
        wizard = self.env["his.template.upload"].create(
            {
                "report_id": report.id,
                "draft_id": self.id,
                "file": self.with_context(bin_size=False).file,
                "filename": f"{report.name}.odt",
                "test_res_id": record.id,
            }
        )
        return wizard._his_open_draft_form()
