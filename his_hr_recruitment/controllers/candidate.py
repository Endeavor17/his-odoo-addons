from odoo import fields, http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.http import request
from odoo.tools import format_datetime


class HisHrCandidate(http.Controller):
    """La page personnelle du candidat, atteinte par le lien envoye : choisir
    un creneau, repondre a l'offre, donner (ou non) son accord pour le vivier.
    Elle ne montre que le prenom et l'intitule du poste."""

    def _app(self, token):
        if not token:
            return request.env["hr.applicant"]
        return (
            request.env["hr.applicant"]
            .sudo()
            .with_context(active_test=False)
            .search([("his_token", "=", token)], limit=1)
        )

    def _mode(self, app):
        if not app._his_link_valid():
            return "expired"
        if app.his_state == "kept":
            return "book"
        if app.his_state == "offer":
            return "offer"
        if app.his_state in ("refused", "declined") and not app.his_pool_answered and not app.his_pool_consent:
            return "pool"
        return "done"

    def _page(self, app, message=None, status=200):
        request.update_context(lang=his_lang(request.env, app.sudo().partner_id.lang))
        values = {"app": app, "mode": "invalid", "message": message, "slots": [], "degrees": []}
        if app:
            values.update(
                mode=self._mode(app),
                first_name=(app.partner_name or "").split()[0] if app.partner_name else "",
                job=app.job_id.name,
            )
            if values["mode"] == "book":
                slots = (
                    request.env["his.hr.interview.slot"]
                    .sudo()
                    .search(
                        [("job_id", "=", app.job_id.id), ("state", "=", "free"), ("start", ">", fields.Datetime.now())]
                    )
                )
                values["slots"] = [
                    (s.id, format_datetime(request.env, s.start, tz=s._his_tz(), dt_format="EEEE d MMMM y, HH:mm"))
                    for s in slots
                ]
                values["degrees"] = request.env["hr.recruitment.degree"].sudo().search([])
        return request.render("his_hr_recruitment.candidate_page", values, status=status)

    @http.route(
        "/his/hr/candidate/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def show(self, token, **kw):
        app = self._app(token)
        if not app:
            return self._page(app, status=404)
        return self._page(app)

    @staticmethod
    def _date(value):
        """Une date du formulaire, ou None si elle n'est pas lisible ; vide = False."""
        if not value:
            return False
        try:
            return fields.Date.to_date(value)
        except ValueError:
            return None

    @http.route(
        "/his/hr/candidate/<string:token>/book",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def book(self, token, slot_id=None, degree_id=None, availability=None, birthdate=None, address=None, **kw):
        app = self._app(token)
        if not app:
            return self._page(app, status=404)
        if self._mode(app) != "book":
            return self._page(app)
        dates = {"availability": self._date(availability), "his_birthdate": self._date(birthdate)}
        if None in dates.values():
            return self._page(app, message="date")
        slot = (
            request.env["his.hr.interview.slot"].sudo().browse(int(slot_id)).exists()
            if (slot_id or "").isdigit()
            else None
        )
        if not slot:
            return self._page(app, message="choose")
        vals = dict(dates, his_address=(address or "").strip()[:500] or False)
        degree = (
            request.env["hr.recruitment.degree"].sudo().browse(int(degree_id)).exists()
            if (degree_id or "").isdigit()
            else None
        )
        if degree:
            vals["type_id"] = degree.id
        app.write(vals)
        if not slot._his_book(app):
            return self._page(app, message="taken")
        return self._page(app, message="booked")

    @http.route(
        "/his/hr/candidate/<string:token>/offer",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def offer(self, token, answer=None, reason=None, **kw):
        app = self._app(token)
        if not app:
            return self._page(app, status=404)
        if self._mode(app) == "offer" and app._his_answer_offer(
            answer, (reason or "")[:500], request.httprequest.remote_addr
        ):
            return self._page(app, message="accepted" if answer == "accept" else "declined")
        return self._page(app)

    @http.route(
        "/his/hr/candidate/<string:token>/pool",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def pool(self, token, answer=None, **kw):
        app = self._app(token)
        if not app:
            return self._page(app, status=404)
        if self._mode(app) == "pool" and app._his_answer_pool(answer):
            return self._page(app, message="pool")
        return self._page(app)
