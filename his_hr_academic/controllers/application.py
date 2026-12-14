from odoo import http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.http import request

from ..models.hr_applicant import FORM_STATES, MAX_WISHES


class HisAcadApplication(http.Controller):
    """1.3: the academic application form behind the personal link (no website needed).
    Shows only the first name and the teaching call; everything is read in sudo."""

    def _app(self, token):
        Applicant = request.env["hr.applicant"].sudo().with_context(active_test=False)
        app = (
            Applicant.search([("his_token", "=", token), ("his_is_academic", "=", True)], limit=1)
            if token
            else Applicant
        )
        return app

    @staticmethod
    def _int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def _values_from_post(self, post):
        modules = [self._int(post.get(f"module_{rank}")) for rank in range(1, MAX_WISHES + 1)]
        return {
            "faculty_id": self._int(post.get("faculty_id")),
            "specialty_id": self._int(post.get("specialty_id")),
            "grade": post.get("grade") or False,
            "degree": post.get("degree") or False,
            "hours": post.get("hours") or False,
            "module_ids": [m for m in modules if m],
            "wishes_text": post.get("wishes_text") or "",
            "daypart_ids": [self._int(d) for d in request.httprequest.form.getlist("daypart_ids") if self._int(d)],
            "teach_ar": bool(post.get("teach_ar")),
            "teach_fr": bool(post.get("teach_fr")),
            "teach_en": bool(post.get("teach_en")),
            "consent": bool(post.get("consent")),
            "phone": post.get("phone") or "",
        }

    def _form_values(self, app, values=None, errors=()):
        """What application_form needs; also used by the /jobs page (his_hr_academic_jobs)."""
        env = request.env
        if values is None:
            wishes = app.his_acad_wish_ids.sorted("sequence") if app else []
            values = {
                "faculty_id": app.his_acad_faculty_id.id if app else 0,
                "specialty_id": app.his_acad_specialty_id.id if app else 0,
                "grade": app.his_acad_grade if app else False,
                "degree": app.his_acad_degree if app else False,
                "hours": app.his_acad_weekly_hours if app else False,
                "module_ids": [w.module_id.id for w in wishes],
                "wishes_text": app.his_acad_wishes_text or "" if app else "",
                "daypart_ids": app.his_acad_daypart_ids.ids if app else [],
                "teach_ar": app.his_acad_teach_ar if app else False,
                "teach_fr": app.his_acad_teach_fr if app else False,
                "teach_en": app.his_acad_teach_en if app else False,
                "consent": app.his_pool_consent if app else False,
                "phone": app.partner_phone or "" if app else "",
            }
        return {
            "v": values,
            "errors": list(errors),
            "ranks": range(1, MAX_WISHES + 1),
            "faculties": env["his.faculty"].sudo().search([]),
            "specialties": env["his.academic.specialty"].sudo().search([]),
            "modules": env["his.academic.module"].sudo().search([], order="faculty_id, code"),
            "grades": env["hr.applicant"]._selection_his_acad_grade(),
            # _description_selection traduit les libelles dans la langue de la page.
            "degrees": env["hr.applicant"]._fields["his_acad_degree"]._description_selection(env),
            "weekly_hours": env["hr.applicant"]._fields["his_acad_weekly_hours"]._description_selection(env),
            "dayparts": env["his.acad.daypart"].sudo().search([]),
        }

    def _page(self, app, mode, values=None, errors=(), status=200):
        request.update_context(lang=his_lang(request.env, request.params.get("lang")))
        lang = request.env.lang
        page = {
            "app": app,
            "mode": mode,
            # La langue choisie suit le formulaire (sinon la reponse revient dans la langue par defaut).
            "action": f"/his/acad/application/{app.his_token}?lang={lang}" if app else "",
        }
        if app:
            page.update(first_name=(app.partner_name or "").split()[0] if app.partner_name else "", job=app.job_id.name)
        if mode == "form":
            page.update(self._form_values(app, values, errors))
        return request.render("his_hr_academic.application_page", page, status=status)

    def _mode(self, app):
        if not app:
            return "invalid"
        if not app._his_link_valid():
            return "expired"
        return "form" if app.active and app.his_acad_state in FORM_STATES else "done"

    @http.route(
        "/his/acad/application/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def show(self, token, **kw):
        app = self._app(token)
        mode = self._mode(app)
        return self._page(app, mode, status=404 if mode == "invalid" else 200)

    @http.route(
        "/his/acad/application/<string:token>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
        website=True,
        multilang=False,
    )
    def submit(self, token, **post):
        app = self._app(token)
        mode = self._mode(app)
        if mode != "form":
            return self._page(app, mode, status=404 if mode == "invalid" else 200)
        values = self._values_from_post(post)
        errors = app._his_acad_submit_form(values)
        if errors:
            return self._page(app, "form", values, errors)
        return self._page(app, "thanks")
