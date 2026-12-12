import base64

from odoo import http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools.mimetypes import guess_mimetype

DOC_TYPES = {"application/pdf", "image/jpeg", "image/png"}
PHOTO_TYPES = {"image/jpeg", "image/png"}


class HisHrHiringUpload(http.Controller):
    """Page publique de depot des pieces et de la photo, atteinte par le lien
    envoye a la recrue. Le type se lit sur les octets, jamais sur ce que
    declare le navigateur ; chaque fichier est juge seul."""

    def _hiring(self, token):
        if not token:
            return request.env["his.hr.hiring"]
        return request.env["his.hr.hiring"].sudo().search([("token", "=", token)], limit=1)

    def _page(self, hiring, received=(), refused=(), status=200):
        # La recrue n'a pas encore de compte : la langue de l'etablissement.
        request.update_context(lang=his_lang(request.env))
        valid = bool(hiring) and hiring._his_link_valid()
        values = {
            "hiring": hiring,
            "valid": valid,
            "expired": bool(hiring) and hiring.state in ("collecting", "checking") and not valid,
            "first_name": (hiring.name or "").split()[0] if hiring and hiring.name else "",
            "rows": hiring.document_ids.filtered(lambda d: d.state in ("missing", "rejected", "uploaded"))
            if valid
            else [],
            "need_photo": valid and not hiring.image_1920,
            "received": received,
            "refused": refused,
            "max_mb": hiring._his_param("upload_max_mb", 10) if hiring else 10,
        }
        return request.render("his_hr_lifecycle.hiring_upload_page", values, status=status)

    @http.route(
        "/his/hr/hiring/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def show(self, token, **kw):
        hiring = self._hiring(token)
        if not hiring:
            return self._page(hiring, status=404)
        return self._page(hiring)

    @http.route(
        "/his/hr/hiring/<string:token>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def upload(self, token, **kw):
        hiring = self._hiring(token)
        if not hiring:
            return self._page(hiring, status=404)
        if not hiring._his_link_valid():
            return self._page(hiring)
        limit = hiring._his_param("upload_max_mb", 10) * 1024 * 1024
        received, refused = [], []
        for key, storage in request.httprequest.files.items():
            if not storage or not storage.filename:
                continue
            data = storage.read(limit + 1)
            if key == "photo":
                label, allowed = "Photo", PHOTO_TYPES
                target = None
            elif key.startswith("doc_") and key[4:].isdigit():
                target = hiring.document_ids.filtered(lambda d, i=int(key[4:]): d.id == i)
                if not target:
                    continue
                label, allowed = target.type_id.name, DOC_TYPES
            else:
                continue
            if len(data) > limit:
                refused.append((label, "too_large"))
                continue
            if guess_mimetype(data) not in allowed:
                refused.append((label, "type"))
                continue
            if target is None:
                if hiring.image_1920:
                    refused.append((label, "photo_kept"))
                    continue
                try:
                    # Un PNG tronque passe guess_mimetype mais pas PIL.
                    with request.env.cr.savepoint():
                        hiring.image_1920 = base64.b64encode(data)
                except (UserError, ValueError):
                    refused.append((label, "type"))
                    continue
            else:
                if target.state == "accepted":
                    refused.append((label, "accepted"))
                    continue
                target.write({"file": base64.b64encode(data), "file_name": storage.filename, "state": "uploaded"})
            received.append(label)
        return self._page(hiring, received=received, refused=refused)
