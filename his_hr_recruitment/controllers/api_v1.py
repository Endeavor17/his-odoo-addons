"""Point d'entree public du recrutement, pour n'importe quel site (le site
HIS sera refait) : GET jobs, POST applications, sous /his/hr/api/v1/.

Le formulaire est une page publique sans secret : CORS n'est PAS la
frontiere de securite. Les defenses sont dans le gestionnaire, sur le modele
de Campus+ (application_api.py), sans en dependre : liste d'origines, limite
par adresse et par email, vraie adresse derriere le proxy, taille maximale,
validation stricte, messages generiques. Cree un hr.applicant seulement :
jamais de his.person ni de contact.
"""

import base64
import binascii
import json
import logging
from datetime import timedelta

from odoo import fields, http, tools
from odoo.http import request
from odoo.tools import config
from odoo.tools.mimetypes import guess_mimetype

_logger = logging.getLogger(__name__)

# Un CV de 5 Mo en base64 fait ~6,7 Mo : le plafond de la route laisse cette
# marge, la limite fine (his_hr.api_max_cv_mb) se verifie sur les octets.
MAX_BODY_BYTES = 8 * 1024 * 1024
PREFIX = "/his/hr/api/v1"
PROPERTY_TYPES = {"char", "text", "boolean", "integer", "float", "selection", "date"}


# Meme reponse pour une candidature neuve ou deja recue : rien a deduire de l'exterieur.
RECEIVED = {"success": True, "message": "Application received."}


class HisHrRecruitmentApi(http.Controller):
    # --- Outils ------------------------------------------------------------------

    def _param(self, key, default):
        return request.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default)

    def _int_param(self, key, default):
        try:
            return int(self._param(key, default) or default)
        except ValueError:
            return default

    def _origin_allowed(self, origin):
        raw = (self._param("api_allowed_origins", "") or "").strip()
        if not raw or raw == "*":
            # Vide = pas encore configure : ouvert pour tester, le README dit de fermer.
            return True
        allowed = {item.strip().rstrip("/") for item in raw.split(",") if item.strip()}
        return (origin or "").rstrip("/") in allowed

    def _json(self, payload, status=200):
        response = request.make_response(
            json.dumps(payload, ensure_ascii=False), headers=[("Content-Type", "application/json; charset=utf-8")]
        )
        response.status_code = status
        origin = request.httprequest.headers.get("Origin")
        if origin and self._origin_allowed(origin):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response

    def _error(self, code, message, status):
        return self._json({"success": False, "error_code": code, "error": message}, status=status)

    def _client_ip(self):
        """remote_addr, jamais un en-tete : X-Forwarded-For est ecrit par
        l'appelant. Avec proxy_mode, Odoo (ProxyFix) a deja resolu le client."""
        return request.httprequest.remote_addr or ""

    def _client_ip_is_the_proxy(self):
        """ProxyFix ne tourne que si X-Forwarded-Host arrive aussi : sans lui,
        remote_addr est le proxy et tous les candidats partagent une adresse."""
        if not config["proxy_mode"]:
            return False
        headers = request.httprequest.headers
        return bool(headers.get("X-Forwarded-For")) and not headers.get("X-Forwarded-Host")

    def _rate_limited(self, ip, email, exclude_id):
        window = self._int_param("api_rate_window_minutes", 60)
        max_ip = self._int_param("api_rate_ip", 20)
        max_email = self._int_param("api_rate_email", 3)
        if ip and self._client_ip_is_the_proxy():
            _logger.warning(
                "HR recruitment API: remote_addr (%s) is the reverse proxy (X-Forwarded-For without "
                "X-Forwarded-Host): per-address limit stood down, per-email limit kept. Fix the proxy.",
                ip,
            )
            ip = None
        since = fields.Datetime.now() - timedelta(minutes=window)
        Log = request.env["his.hr.api.request"].sudo()
        base = [("create_date", ">=", since), ("id", "!=", exclude_id)]
        if ip and Log.search_count([*base, ("ip", "=", ip)]) >= max_ip:
            return True
        return bool(email) and Log.search_count([*base, ("email", "=", email)]) >= max_email

    def _preflight(self):
        """Pas de cors= sur les routes : Odoo y ajouterait son propre « * »
        APRES notre en-tete, et un Access-Control-Allow-Origin a deux valeurs
        est refuse par les navigateurs. Le pre-vol est donc repondu ici."""
        response = self._json({}, status=204)
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Max-Age"] = "86400"
        return response

    def _guard_origin(self):
        origin = request.httprequest.headers.get("Origin", "")
        if origin and not self._origin_allowed(origin):
            return self._error("origin_not_allowed", "This origin is not allowed.", 403)
        return None

    @staticmethod
    def _questions(job):
        questions = []
        for prop in job.applicant_properties_definition or []:
            if prop.get("type") not in PROPERTY_TYPES:
                continue
            question = {"name": prop["name"], "label": prop.get("string") or prop["name"], "type": prop["type"]}
            if prop["type"] == "selection":
                question["options"] = [list(option) for option in prop.get("selection") or []]
            questions.append(question)
        return questions

    # --- GET jobs ------------------------------------------------------------------

    @http.route(
        PREFIX + "/jobs",
        type="http",
        auth="public",
        methods=["GET", "OPTIONS"],
        csrf=False,
        save_session=False,
    )
    def jobs(self, **kw):
        refused = self._guard_origin()
        if refused:
            return refused
        if request.httprequest.method == "OPTIONS":
            return self._preflight()
        Job = request.env["hr.job"].sudo()
        jobs = Job.search(Job._his_open_domain())
        return self._json(
            {
                "success": True,
                "jobs": [
                    {
                        "id": job.id,
                        "title": job.name,
                        "department": job.department_id.name or "",
                        "description": job.description or "",
                        "location": job.address_id.display_name or "",
                        "contract_type": job.contract_type_id.name or "",
                        "closing_date": fields.Date.to_string(job.his_closing_date) if job.his_closing_date else None,
                        "questions": self._questions(job),
                    }
                    for job in jobs
                ],
            }
        )

    # --- POST applications -------------------------------------------------------------

    @http.route(
        PREFIX + "/applications",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
        save_session=False,
        max_content_length=MAX_BODY_BYTES,
    )
    def apply(self, **kw):
        refused = self._guard_origin()
        if refused:
            return refused
        if request.httprequest.method == "OPTIONS":
            return self._preflight()
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True) or "{}")
        except (ValueError, UnicodeDecodeError):
            payload = None
        if not isinstance(payload, dict):
            return self._error("invalid_json", "Request body must be a JSON object.", 400)

        raw_email = payload.get("email")
        email = tools.email_normalize(raw_email) if isinstance(raw_email, str) else False
        ip = self._client_ip()
        log = request.env["his.hr.api.request"].sudo().create({"ip": ip or False, "email": email or False})
        if self._rate_limited(ip, email, log.id):
            log.outcome = "rate_limited"
            return self._error("rate_limited", "Too many submissions. Please try again later.", 429)

        Job = request.env["hr.job"].sudo()
        job_id = payload.get("job_id")
        job = Job.search([*Job._his_open_domain(), ("id", "=", job_id)]) if isinstance(job_id, int) else Job
        if not job:
            log.outcome = "job_not_open"
            return self._error("job_not_open", "This job is not open for applications.", 404)

        error, values = self._validate(payload, job, email)
        if error:
            log.outcome = error[0]
            return self._error(*error)

        Applicant = request.env["hr.applicant"].sudo()
        duplicate = Applicant.search(
            [
                ("job_id", "=", job.id),
                ("email_normalized", "=", email),
                ("his_state", "not in", ("refused", "declined")),
            ],
            limit=1,
        )
        if duplicate:
            log.write({"outcome": "duplicate", "applicant_id": duplicate.id})
            return self._json(RECEIVED, 201)

        cv = values.pop("cv")
        try:
            applicant = Applicant.create(dict(values, job_id=job.id))
            request.env["ir.attachment"].sudo().create(
                {
                    "name": cv["filename"],
                    "raw": cv["data"],
                    "res_model": "hr.applicant",
                    "res_id": applicant.id,
                    "mimetype": "application/pdf",
                }
            )
        except Exception:  # pylint: disable=broad-exception-caught
            # Volontaire : aucune trace ne doit fuir vers le site public.
            _logger.exception("HR recruitment API: application could not be recorded")
            log.outcome = "processing_error"
            return self._error("processing_error", "We could not record your application. Please try again.", 500)
        log.write({"outcome": "created", "applicant_id": applicant.id})
        return self._json(RECEIVED, 201)

    # --- Validation stricte ---------------------------------------------------------------

    def _validate(self, payload, job, email):
        """((code, message, statut), None) ou (None, valeurs pour hr.applicant)."""

        def bad(code, message, status=422):
            return (code, message, status), None

        name = payload.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            return bad("missing_field", "The full name is required (200 characters at most).")
        if not email:
            return bad("invalid_email", "The email address is not valid.")
        phone = payload.get("phone")
        if not isinstance(phone, str) or not phone.strip() or len(phone) > 40:
            return bad("missing_field", "The phone number is required.")
        consent = payload.get("pool_consent")
        if not isinstance(consent, bool):
            return bad("consent_required", "Say explicitly whether we may keep your CV in our talent pool.")
        source = payload.get("source") or ""
        if not isinstance(source, str):
            return bad("missing_field", "The source must be text.")

        answers = payload.get("answers") or {}
        if not isinstance(answers, dict):
            return bad("invalid_answer", "Answers must be an object.")
        properties = {}
        for question in self._questions(job):
            coerced = self._coerce(question, answers.get(question["name"]))
            if coerced is None:
                return bad("invalid_answer", "Please answer: %s" % question["label"])
            properties[question["name"]] = coerced

        cv = payload.get("cv")
        if not isinstance(cv, dict) or not isinstance(cv.get("content_base64"), str):
            return bad("invalid_cv", "A CV in PDF is required.")
        try:
            data = base64.b64decode(cv["content_base64"], validate=True)
        except (binascii.Error, ValueError):
            return bad("invalid_cv", "The CV could not be read.")
        if len(data) > self._int_param("api_max_cv_mb", 5) * 1024 * 1024:
            return bad("cv_too_large", "The CV is too large.", 413)
        if guess_mimetype(data) != "application/pdf":
            return bad("invalid_cv", "The CV must be a PDF file.")
        filename = cv.get("filename") if isinstance(cv.get("filename"), str) else "cv.pdf"

        return None, {
            "partner_name": name.strip(),
            "email_from": email,
            "partner_phone": phone.strip(),
            "his_pool_consent": consent,
            "his_source": source.strip()[:64] or False,
            "applicant_properties": properties,
            "cv": {"filename": (filename.strip() or "cv.pdf")[:120], "data": data},
        }

    @staticmethod
    def _coerce(question, value):
        """La reponse au type de la question, ou None si elle manque ou ne colle pas."""
        kind = question["type"]
        if kind == "boolean":
            return value if isinstance(value, bool) else None
        if value is None or value == "":
            return None
        if kind in ("char", "text"):
            return value.strip()[:2000] if isinstance(value, str) and value.strip() else None
        if kind == "integer":
            return value if isinstance(value, int) and not isinstance(value, bool) else None
        if kind == "float":
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        if kind == "selection":
            keys = {option[0] for option in question.get("options", [])}
            return value if value in keys else None
        if kind == "date":
            try:
                return fields.Date.to_string(fields.Date.to_date(value)) if isinstance(value, str) else None
            except ValueError:
                return None
        return None
