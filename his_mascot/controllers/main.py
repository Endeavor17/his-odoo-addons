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
