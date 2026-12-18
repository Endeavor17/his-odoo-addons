# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import http
from odoo.exceptions import AccessDenied
from odoo.http import request


class HisMascotController(http.Controller):
    @http.route("/his_mascot/message", type="jsonrpc", auth="user", methods=["POST"])
    def message(self, text):
        # un seul argument : ni contexte, ni enregistrement, ni historique
        if not request.env.user._is_internal():
            raise AccessDenied()
        return request.env["his.mascot.pipeline"]._reply(text)

    @http.route("/his_mascot/guide", type="http", auth="user", methods=["GET"], readonly=True)
    def guide(self, download=None):
        if not request.env.user._is_internal():
            raise request.not_found()
        company = request.env.company.sudo()
        if not company._his_mascot_has_guide():
            raise request.not_found()
        stream = request.env["ir.binary"]._get_stream_from(
            company,
            "his_mascot_guide_pdf",
            filename=company.his_mascot_guide_filename or "guide.pdf",
            mimetype="application/pdf",
        )
        return stream.get_response(as_attachment=bool(download))
