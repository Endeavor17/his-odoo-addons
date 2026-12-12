import base64

from odoo import http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.http import request


class HisHrAcknowledgementController(http.Controller):
    """Page publique d'une decharge, atteinte par le lien envoye au salarie.
    Elle ne montre que le prenom : le lien peut etre transfere."""

    def _ack(self, token):
        if not token:
            return request.env["his.hr.acknowledgement"]
        return request.env["his.hr.acknowledgement"].sudo().search([("token", "=", token)], limit=1)

    def _page(self, ack, message=None, status=200):
        # La page parle la langue du salarie (le francais sans compte), pas celle du visiteur anonyme.
        emp = ack.employee_id.sudo()
        request.update_context(lang=his_lang(request.env, emp.user_id.lang, emp.work_contact_id.lang))
        values = {
            "ack": ack,
            "first_name": (ack.signer_name or "").split()[0] if ack and ack.signer_name else "",
            "message": message,
            "expired": bool(ack and ack._his_is_expired()),
        }
        return request.render("his_hr_dossier.acknowledgement_page", values, status=status)

    @http.route(
        "/his/hr/ack/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def show(self, token, **kw):
        ack = self._ack(token)
        if not ack or ack.state == "cancelled":
            return self._page(ack.browse(), status=404)
        return self._page(ack)

    @http.route(
        "/his/hr/ack/<string:token>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def sign(self, token, typed_name=None, **kw):
        ack = self._ack(token)
        if not ack or ack.state == "cancelled":
            return self._page(ack.browse(), status=404)
        if ack._his_sign(typed_name, request.httprequest.remote_addr):
            return self._page(ack, message="signed")
        if ack.state == "pending" and not ack._his_is_expired():
            return self._page(ack, message="name")
        return self._page(ack)

    @http.route("/his/hr/ack/<string:token>/pdf", type="http", auth="public", methods=["GET"], sitemap=False)
    def pdf(self, token, **kw):
        ack = self._ack(token)
        # Le PDF porte le nom complet : servi tant que la decharge est a signer, pas apres.
        if not ack or ack.state != "pending" or ack._his_is_expired() or not ack.document:
            return request.not_found()
        return request.make_response(
            base64.b64decode(ack.document),
            headers=[
                ("Content-Type", "application/pdf"),
                ("Content-Disposition", 'inline; filename="%s"' % (ack.document_name or "document.pdf")),
            ],
        )
