from odoo import http
from odoo.addons.website.controllers.form import WebsiteForm
from odoo.http import request

# website (tire par ce module) installe d'office website_crm : son formulaire public creerait des
# pistes dans le pipeline des admissions, qui n'en recoit que par n8n.
CLOSED_MODELS = {"crm.lead"}


class HisWebsiteForm(WebsiteForm):
    @http.route()
    def website_form(self, model_name, **kwargs):
        if model_name in CLOSED_MODELS:
            raise request.not_found()
        return super().website_form(model_name, **kwargs)
