import base64
import json
from datetime import timedelta
from unittest.mock import patch

from odoo.tests import HttpCase, tagged
from odoo.tools import config

from .common import HisRecruitmentCase

ORIGIN = "https://www.his.test"
JOBS = "/his/hr/api/v1/jobs"
APPLY = "/his/hr/api/v1/applications"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
EXE = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" + b"\x00" * 64


@tagged("post_install", "-at_install")
class TestApi(HttpCase, HisRecruitmentCase):
    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("his_hr.api_allowed_origins", ORIGIN)
        self.job_open.sudo().applicant_properties_definition = [
            {"name": "q_licence", "string": "Driving licence?", "type": "boolean"},
            {"name": "q_years", "string": "Years of experience", "type": "integer"},
            {
                "name": "q_level",
                "string": "French level",
                "type": "selection",
                "selection": [["b2", "B2"], ["c1", "C1"]],
            },
        ]

    def _payload(self, **kw):
        payload = {
            "job_id": self.job_open.id,
            "name": "Karima Web",
            "email": "karima@web.test",
            "phone": "0770 12 34 56",
            "cv": {"filename": "cv.pdf", "content_base64": base64.b64encode(PDF).decode()},
            "answers": {"q_licence": True, "q_years": 4, "q_level": "c1"},
            "pool_consent": False,
            "source": "his-website",
        }
        payload.update(kw)
        return payload

    def _post(self, payload, origin=ORIGIN, raw=None, headers=None):
        all_headers = {"Content-Type": "application/json", "Origin": origin}
        all_headers.update(headers or {})
        data = raw if raw is not None else json.dumps(payload).encode()
        return self.url_open(APPLY, data=data, headers=all_headers)

    def _applicants(self):
        return (
            self.env["hr.applicant"].sudo().with_context(active_test=False).search([("job_id", "=", self.job_open.id)])
        )

    def test_jobs_lists_only_open_staff_jobs(self):
        closed = self.env["hr.job"].create(
            {
                "name": "Closed staff job",
                "his_staff": True,
                "his_published": True,
                "his_closing_date": self.today - timedelta(days=1),
            }
        )
        hidden = self.env["hr.job"].create({"name": "Unpublished staff job", "his_staff": True})
        plain = self.env["hr.job"].create({"name": "Plain job"})
        body = self.url_open(JOBS, headers={"Origin": ORIGIN}).json()
        self.assertTrue(body["success"])
        ids = [job["id"] for job in body["jobs"]]
        self.assertIn(self.job_open.id, ids)
        for job in (closed, hidden, plain):
            self.assertNotIn(job.id, ids)
        mine = next(job for job in body["jobs"] if job["id"] == self.job_open.id)
        self.assertEqual([q["name"] for q in mine["questions"]], ["q_licence", "q_years", "q_level"])
        self.assertEqual(mine["questions"][2]["options"], [["b2", "B2"], ["c1", "C1"]])

    def test_apply_creates_staff_applicant_only(self):
        persons = self.env["his.person"].sudo().search_count([])
        response = self._post(self._payload())
        self.assertEqual(response.status_code, 201, response.text)
        app = self._applicants()
        self.assertEqual(len(app), 1)
        self.assertEqual(app.his_state, "review")
        self.assertEqual(app.his_source, "his-website")
        self.assertFalse(app.partner_id)
        self.assertEqual(self.env["his.person"].sudo().search_count([]), persons)
        cv = self.env["ir.attachment"].sudo().search([("res_model", "=", "hr.applicant"), ("res_id", "=", app.id)])
        self.assertEqual(cv.mimetype, "application/pdf")
        values = {p["name"]: p.get("value") for p in app.read(["applicant_properties"])[0]["applicant_properties"]}
        self.assertEqual(values["q_years"], 4)
        self.assertEqual(values["q_level"], "c1")
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), ORIGIN)

    def test_preflight_echoes_one_origin(self):
        response = self.opener.options(
            self.base_url() + APPLY,
            headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"},
            timeout=10,
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), ORIGIN)
        self.assertIn("POST", response.headers.get("Access-Control-Allow-Methods"))

    def test_disallowed_origin(self):
        self.assertEqual(self._post(self._payload(), origin="https://evil.test").status_code, 403)
        self.assertFalse(self._applicants())

    def test_not_json(self):
        self.assertEqual(self._post(None, raw=b"not json").status_code, 400)
        self.assertEqual(self._post(None, raw=b"[1, 2]").status_code, 400)

    def test_missing_answer(self):
        response = self._post(self._payload(answers={"q_licence": True, "q_years": 4}))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error_code"], "invalid_answer")
        bad = self._post(self._payload(answers={"q_licence": True, "q_years": "four", "q_level": "c1"}))
        self.assertEqual(bad.status_code, 422)
        self.assertFalse(self._applicants())

    def test_consent_absent(self):
        payload = self._payload()
        del payload["pool_consent"]
        response = self._post(payload)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error_code"], "consent_required")
        self.assertEqual(self._post(self._payload(pool_consent="yes")).status_code, 422)

    def test_cv_disguised_exe(self):
        cv = {"filename": "cv.pdf", "content_base64": base64.b64encode(EXE).decode()}
        response = self._post(self._payload(cv=cv))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error_code"], "invalid_cv")
        self.assertFalse(self._applicants())

    def test_cv_too_large(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.api_max_cv_mb", 1)
        big = PDF + b"0" * (1024 * 1024 + 10)
        cv = {"filename": "cv.pdf", "content_base64": base64.b64encode(big).decode()}
        self.assertEqual(self._post(self._payload(cv=cv)).status_code, 413)
        self.assertFalse(self._applicants())

    def test_rate_limit_per_email(self):
        codes = [self._post(self._payload()).status_code for _i in range(4)]
        self.assertEqual(codes, [201, 201, 201, 429])
        self.assertEqual(len(self._applicants()), 1)

    def test_closed_job(self):
        self.job_open.sudo().his_published = False
        self.assertEqual(self._post(self._payload()).status_code, 404)
        self.assertEqual(self._post(self._payload(job_id="x")).status_code, 404)

    def test_duplicate_returns_201_without_creating(self):
        first = self._post(self._payload(email="karima.dup@web.test"))
        response = self._post(self._payload(email="KARIMA.dup@web.test"))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), first.json(), "a repeat answers exactly like a new application")
        self.assertNotIn("reference", response.json())
        self.assertEqual(len(self._applicants()), 1)

    def test_invalid_email(self):
        response = self._post(self._payload(email="not-an-email"))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error_code"], "invalid_email")

    def test_proxy_without_forwarded_host_stands_down_ip_limit(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.api_rate_ip", 2)
        with patch.dict(config.options, {"proxy_mode": True}):
            codes = [
                self._post(
                    self._payload(email="c%s@web.test" % i), headers={"X-Forwarded-For": "203.0.113.%s" % i}
                ).status_code
                for i in range(4)
            ]
        self.assertNotIn(429, codes)

    def test_ip_limit_applies_without_proxy(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.api_rate_ip", 2)
        codes = [self._post(self._payload(email="d%s@web.test" % i)).status_code for i in range(3)]
        self.assertEqual(codes[-1], 429)
