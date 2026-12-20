from odoo import http
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.http import request

from ..models.his_acad_profile import CAMPUS_FIELDS, MAX_ONLINE_WISHES
from ..models.hr_applicant import FORM_STATES, MAX_WISHES


def to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def wishes_from_post(post, prefix, count):
    """The wishes of a form (also the renewal survey): fields <prefix>module_<rank>,
    <prefix>taught_<rank>, <prefix>inspec_<rank>, <prefix>lang_<rank>, <prefix>years_<rank>;
    a rank without module is skipped."""
    wishes = []
    for rank in range(1, count + 1):
        module = to_int(post.get(f"{prefix}module_{rank}"))
        if module:
            wishes.append(
                {
                    "module_id": module,
                    "taught_before": post.get(f"{prefix}taught_{rank}") or False,
                    "in_specialty": post.get(f"{prefix}inspec_{rank}") or False,
                    "language": post.get(f"{prefix}lang_{rank}") or False,
                    "years_taught": to_int(post.get(f"{prefix}years_{rank}"), None),
                }
            )
    return wishes


def wish_dicts(wishes):
    """Saved wishes shown again in a form."""
    return [
        {
            "module_id": w.module_id.id,
            "taught_before": w.taught_before,
            "in_specialty": w.in_specialty,
            "language": w.language,
            # Un voeu d'avant le formulaire v2 n'a pas de reponse : rien de choisi.
            "years_taught": w.years_taught if w.language else None,
        }
        for w in wishes.sorted("sequence")
    ]


def grouped_modules(modules):
    """[(department name, modules)] for the <optgroup> of the module lists."""
    groups = {}
    for module in modules:
        groups.setdefault(module.faculty_id, modules.browse())
        groups[module.faculty_id] |= module
    return [(faculty.name or "", mods) for faculty, mods in groups.items()]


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

    def _values_from_post(self, post):
        form = request.httprequest.form
        return {
            "faculty_id": to_int(post.get("faculty_id")),
            "specialty_id": to_int(post.get("specialty_id")),
            "grade": post.get("grade") or False,
            "degree": post.get("degree") or False,
            "hours": post.get("hours") or False,
            "wishes": wishes_from_post(post, "", MAX_WISHES),
            "wishes_text": post.get("wishes_text") or "",
            "daypart_ids": [to_int(d) for d in form.getlist("daypart_ids") if to_int(d)],
            "days_unknown": bool(post.get("days_unknown")),
            "consent": bool(post.get("consent")),
            "phone": post.get("phone") or "",
            "name_ar": post.get("name_ar") or "",
            "university_id": to_int(post.get("university_id")),
            "university_pick": post.get("university_id") or "",
            "university_other": post.get("university_other") or "",
            "specialization": post.get("specialization") or "",
            "years_teaching": to_int(post.get("years_teaching"), None),
            "campus": post.get("campus") or False,
            "online_wishes": wishes_from_post(post, "o", MAX_ONLINE_WISHES),
            **{key: post.get(key) or False for key in CAMPUS_FIELDS},
            "tool_ids": [to_int(t) for t in form.getlist("tool_ids") if to_int(t)],
        }

    def _form_values(self, app, values=None, errors=()):
        """What application_form needs; also used by the /jobs page (his_hr_academic_jobs)."""
        env = request.env
        if values is None:
            values = self._saved_values(app) if app else self._empty_values()
        modules = env["his.academic.module"].sudo().search([], order="faculty_id, code")
        Applicant = env["hr.applicant"]
        wish_langs = env["his.acad.wish"]._fields["language"]._description_selection(env)
        return {
            "v": values,
            "errors": list(errors),
            "ranks": range(1, MAX_WISHES + 1),
            "online_ranks": range(1, MAX_ONLINE_WISHES + 1),
            "faculties": env["his.faculty"].sudo().search([]),
            "specialties": env["his.academic.specialty"].sudo().search([]),
            "module_groups": grouped_modules(modules),
            "online_groups": grouped_modules(Applicant.sudo()._his_acad_online_modules().sorted("code")),
            "grades": Applicant._selection_his_acad_grade(),
            # _description_selection traduit les libelles dans la langue de la page.
            "degrees": Applicant._fields["his_acad_degree"]._description_selection(env),
            "weekly_hours": Applicant._fields["his_acad_weekly_hours"]._description_selection(env),
            "dayparts": env["his.acad.daypart"].sudo().search([]),
            "universities": env["his.acad.university"].sudo().search([]),
            "wish_langs": wish_langs,
            "lang_names": dict(wish_langs),
            "flipped_levels": Applicant._fields["his_acad_flipped_level"]._description_selection(env),
            "lang_levels": Applicant._fields["his_acad_level_ar"]._description_selection(env),
            "tools": env["his.acad.digital.tool"].sudo().search([]),
        }

    @staticmethod
    def _empty_values():
        return {
            "faculty_id": 0,
            "specialty_id": 0,
            "grade": False,
            "degree": False,
            "hours": False,
            "wishes": [],
            "wishes_text": "",
            "daypart_ids": [],
            "days_unknown": False,
            "consent": False,
            "phone": "",
            "name_ar": "",
            "university_id": 0,
            "university_pick": "",
            "university_other": "",
            "specialization": "",
            "years_teaching": "",
            "campus": False,
            "online_wishes": [],
            **dict.fromkeys(CAMPUS_FIELDS, False),
            "tool_ids": [],
        }

    @staticmethod
    def _saved_values(app):
        wishes = app.his_acad_wish_ids
        return {
            "faculty_id": app.his_acad_faculty_id.id,
            "specialty_id": app.his_acad_specialty_id.id,
            "grade": app.his_acad_grade,
            "degree": app.his_acad_degree,
            "hours": app.his_acad_weekly_hours,
            "wishes": wish_dicts(wishes.filtered(lambda w: not w.online))[:MAX_WISHES],
            "wishes_text": app.his_acad_wishes_text or "",
            "daypart_ids": app.his_acad_daypart_ids.ids,
            "days_unknown": app.his_acad_days_unknown,
            "consent": app.his_pool_consent,
            "phone": app.partner_phone or "",
            "name_ar": app.his_acad_name_ar or "",
            "university_id": app.his_acad_university_id.id,
            "university_pick": "",
            "university_other": app.his_acad_university_other or "",
            "specialization": app.his_acad_specialization or "",
            # Jamais repondu (candidature d'avant le formulaire v2) : case vide, pas 0.
            "years_teaching": app.his_acad_years_teaching if app.his_acad_specialization else "",
            "campus": app.his_acad_campus,
            "online_wishes": wish_dicts(wishes.filtered("online"))[:MAX_ONLINE_WISHES],
            **{key: app[field] for key, field in CAMPUS_FIELDS.items()},
            "tool_ids": app.his_acad_tool_ids.ids,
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
