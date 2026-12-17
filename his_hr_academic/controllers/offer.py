import base64
import logging

from odoo import http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import ConcurrencyError
from odoo.http import request
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

_logger = logging.getLogger(__name__)


class HisAcadOffer(http.Controller):
    """HR-03: the teacher reads the priced offer behind a personal link and answers it. The token
    is the only key: one sheet, read in sudo. Opening the page (GET) never answers."""

    def _sheet(self, token):
        return request.env["his.acad.sheet"].sudo().search([("offer_token", "=", token)], limit=1)

    def _page(self, sheet, error=False, failed=False):
        lang = request.params.get("lang")
        request.update_context(lang=his_lang(request.env, lang) if lang or not sheet else sheet._his_teacher_lang())
        sheet = sheet.with_env(request.env(su=True))
        return request.render(
            "his_hr_academic.offer_page",
            {"sheet": sheet, "token": sheet.offer_token, "lang": request.env.lang, "error": error, "failed": failed},
            status=200 if sheet else 404,
        )

    @http.route(
        "/his/acad/offer/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def show(self, token, **kw):
        return self._page(self._sheet(token))

    @http.route(
        "/his/acad/offer/<string:token>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def answer(self, token, answer=None, reason=None, **kw):
        sheet = self._sheet(token)
        if not sheet or answer not in ("accept", "decline"):
            return self._page(sheet)
        if answer == "decline" and not (reason or "").strip():
            return self._page(sheet, error=True)
        # False when it was answered meanwhile: the page then shows the answer recorded.
        try:
            with request.env.cr.savepoint():
                sheet._his_answer(answer == "accept", reason if answer == "decline" else False)
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise  # a double click: Odoo replays the request, which then finds the answer recorded
        except Exception:  # pylint: disable=broad-exception-caught
            # Nothing is half recorded (a contract reprint failed, say): the offer still waits and
            # its link still works; Faculty Affairs find the cause in the log.
            _logger.exception("Offer %s: the teacher's answer could not be recorded", sheet.id)
            request.env.invalidate_all()
            return self._page(sheet, failed=True)
        return self._page(sheet)

    @http.route(
        "/his/acad/offer/<string:token>/pdf",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def pdf(self, token, **kw):
        sheet = self._sheet(token)
        if not sheet.offer_pdf:
            raise request.not_found()
        return request.make_response(
            base64.b64decode(sheet.offer_pdf),
            headers=[
                ("Content-Type", "application/pdf"),
                ("Content-Disposition", http.content_disposition(f"HR-03_{sheet.offer_number}.pdf")),
            ],
        )
