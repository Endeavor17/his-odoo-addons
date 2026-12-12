import base64

from odoo import http
from odoo.addons.his_hr_academic.controllers.application import HisAcadApplication
from odoo.addons.website_hr_recruitment.controllers.main import WebsiteHrRecruitment
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools import email_normalize

CV_MAX = 5 * 1024 * 1024
# Signature des fichiers acceptes : l'extension seule ne prouve rien.
CV_MAGIC = {".pdf": b"%PDF", ".docx": b"PK\x03\x04"}


class HisAcadJobs(WebsiteHrRecruitment):
    """/jobs/apply/<job>: a teaching call gets the academic form (name, e-mail, CV, the
    1.3 answers) inside the website layout; staff jobs keep the core page."""

    def _his_page(self, job, values=None, errors=(), thanks=False):
        form = HisAcadApplication()
        page = {"job": job, "thanks": thanks, "main_object": job}
        if not thanks:
            page.update(form._form_values(None, values, errors))
            page["contact"] = (values or {}).get("contact") or {}
        return request.render("his_hr_academic_jobs.apply_page", page)

    @http.route()
    def jobs_apply(self, job, **kwargs):
        if not job.sudo().his_academic:
            return super().jobs_apply(job, **kwargs)
        empty = HisAcadApplication()._form_values(None)["v"]
        return self._his_page(job, values=empty)

    @staticmethod
    def _his_cv(upload):
        """The CV bytes, or None when it is not a PDF/DOCX of at most 5 MB."""
        name = (upload.filename or "").lower() if upload else ""
        ext = next((e for e in CV_MAGIC if name.endswith(e)), None)
        data = upload.read(CV_MAX + 1) if ext else b""
        return data if ext and len(data) <= CV_MAX and data.startswith(CV_MAGIC[ext]) else None

    @http.route(
        "/his/acad/jobs/apply/<model('hr.job'):job>",
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
        sitemap=False,
    )
    def his_acad_apply(self, job, **post):
        if not (job.sudo().his_academic and job.sudo().is_published):
            raise request.not_found()
        form = HisAcadApplication()
        values = form._values_from_post(post)
        contact = {
            "partner_name": (post.get("partner_name") or "").strip()[:128],
            "email_from": email_normalize(post.get("email_from") or "") or "",
        }
        values["contact"] = contact
        errors = request.env["hr.applicant"].sudo()._his_acad_form_errors(values)
        errors += [k for k in ("partner_name", "email_from") if not contact[k]]
        upload = request.httprequest.files.get("cv")
        data = self._his_cv(upload)
        if data is None:
            errors.append("cv")
        try:
            request.env["ir.http"]._verify_request_recaptcha_token("his_acad_apply")
        except (UserError, ValidationError):
            errors.append("captcha")
        if errors:
            return self._his_page(job, values, errors)
        app = (
            request.env["hr.applicant"]
            .sudo()
            .with_context(his_acad_form_filled=True)
            .create({"partner_name": contact["partner_name"], "email_from": contact["email_from"], "job_id": job.id})
        )
        request.env["ir.attachment"].sudo().create(
            {"name": upload.filename, "datas": base64.b64encode(data), "res_model": app._name, "res_id": app.id}
        )
        app.with_context(his_acad_unverified_email=True)._his_acad_submit_form(values)
        return self._his_page(job, thanks=True)
