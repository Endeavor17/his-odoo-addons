import base64
import logging

import pytz
from odoo import SUPERUSER_ID, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang

# Bidi isolates: a Latin date or reference keeps its order in an Arabic paragraph (LRI), a name keeps its own
# direction (FSI). LibreOffice prints 2027/03/15 reversed otherwise.
LTR_START, FSI_START, ISOLATE_END = "\u2066", "\u2068", "\u2069"

_logger = logging.getLogger(__name__)


def ltr(text):
    return f"{LTR_START}{text}{ISOLATE_END}" if text else ""


def fsi(text):
    return f"{FSI_START}{text}{ISOLATE_END}" if text else ""


def ref_ar(ref):
    """The register number on an Arabic form: «المرجع: 0001/RH/HIS/2027», kept left to right."""
    return ltr((ref or "").removeprefix("N° "))


def number(value):
    """5.0 -> 5, 2.5 -> 2.5 (days, hours)."""
    return ("%.2f" % (value or 0.0)).rstrip("0").rstrip(".")


class HisHrDocMixin(models.AbstractModel):
    """The company lines of HR's forms (spec 3.2, 9.3, 9.4), read in sudo: the report groups are the barrier.
    A model gives `_his_doc_company()` and `_his_doc_employee()`."""

    _name = "his.hr.doc.mixin"
    _description = "HR Document Labels"

    his_doc_legal_name = fields.Char(compute="_compute_his_doc_identity")
    his_doc_address = fields.Char(compute="_compute_his_doc_identity")
    his_doc_employer_number = fields.Char(compute="_compute_his_doc_identity")
    his_doc_worker_term = fields.Char(compute="_compute_his_doc_identity")
    # «بالعامل»: one field, so the joined letters are shaped together (a field boundary breaks the joining).
    his_doc_worker_term_bi = fields.Char(compute="_compute_his_doc_identity")
    his_doc_signatory = fields.Char(compute="_compute_his_doc_identity")
    his_doc_name_ar = fields.Char(compute="_compute_his_doc_identity")
    his_doc_job_ar = fields.Char(compute="_compute_his_doc_identity")
    his_doc_department_ar = fields.Char(compute="_compute_his_doc_identity")

    def _his_doc_company(self):
        return self._his_doc_employee().company_id or self.env.company

    def _his_doc_employee(self):
        return self.sudo().employee_id

    def _compute_his_doc_identity(self):
        for record in self:
            company = record._his_doc_company().sudo()
            employee = record._his_doc_employee().sudo()
            ar = employee.with_context(lang=his_lang(self.env, "ar_001"))
            record.his_doc_legal_name = company.his_doc_legal_name or company.name or ""
            record.his_doc_address = company.his_doc_address or ""
            record.his_doc_employer_number = company.his_doc_employer_number or ""
            record.his_doc_worker_term = company.his_doc_worker_term_ar or ""
            record.his_doc_worker_term_bi = "ب" + record.his_doc_worker_term if record.his_doc_worker_term else ""
            # Never guessed (spec 9.4): blank line for the pen when the company names nobody.
            record.his_doc_signatory = company.his_hr_director_user_id.name or ""
            record.his_doc_name_ar = fsi(employee.person_id.nom_arabe or employee.name)
            record.his_doc_job_ar = fsi(record._his_doc_job(ar))
            record.his_doc_department_ar = fsi(ar.department_id.name)

    def _his_doc_job(self, employee):
        return employee.job_id.name or employee.job_title or ""

    def _his_doc_tz(self):
        return pytz.timezone(self._his_doc_employee().tz or "Africa/Algiers")

    def _his_doc_local(self, value):
        """A stored UTC datetime in the employee's time zone."""
        return pytz.utc.localize(value).astimezone(self._his_doc_tz()) if value else None

    def _his_doc_data(self):
        """The personal lines of the French certificates (D4, D5), read in sudo from the employee file: only HR
        Administration prints them. Archived versions count (D4 is printed after the departure); the start date is
        the one of the current employment (a rehire starts again)."""
        employee = self._his_doc_employee().with_context(lang=his_lang(self.env, "fr_FR"), active_test=False)
        version = employee.version_id
        address = ", ".join(filter(None, (version.private_street, version.private_street2, version.private_city)))
        return {
            "birth_date": employee.birthday,
            "birth_place": employee.place_of_birth,
            "ssnid": version.ssnid,
            "home": address,
            "start_date": employee._get_first_contract_date(no_gap=True),
            "job": employee.job_id.name or employee.job_title,
        }

    def _his_doc_take_ref(self, day, required=True):
        """The next number of the employee's company register, for a document decided on `day` (spec 9.5).
        Not `required` (everyday approvals, departures): a company without a Document Code gives no number and a
        note on the record instead of blocking."""
        company = self._his_doc_company().sudo()
        if not (required or company.his_doc_code):
            _logger.warning(
                "%s %s: no register number, company %s has no Document Code", self._name, self.ids, company.id
            )
            self.sudo().message_post(
                body=self.env._("No register number: the company %s has no Document Code.", company.name),
                subtype_xmlid="mail.mt_note",
            )
            return False
        return company.with_company(company)._his_doc_next_ref(day)

    @staticmethod
    def _his_doc_day(day):
        return day.strftime("%d/%m/%Y") if day else ""

    def _his_doc_store(self, report_xmlid, doc_type, name, document=None):
        """Print the document as the system (spec 9.2: the person who triggers it may hold no print right) and
        file it in the employee's file. Returns the his.hr.document (the given one, updated, on a reprint)."""
        self.ensure_one()
        pdf, _type = self.env["ir.actions.report"].with_user(SUPERUSER_ID)._render_py3o(report_xmlid, self.ids)
        vals = {"file": base64.b64encode(pdf), "file_name": f"{name}.pdf", "state": "accepted"}
        if document:
            document.sudo().write(vals)
            return document
        return (
            self.env["his.hr.document"]
            .sudo()
            .create(dict(vals, employee_id=self._his_doc_employee().id, type_id=doc_type.id))
        )

    def _his_doc_notify(self, body, partners, document):
        """A note on the record with the PDF, to the people concerned (internal subtype: never the followers)."""
        self.ensure_one()
        document = document.sudo()
        self.sudo().message_post(
            body=body,
            partner_ids=partners.ids,
            attachments=[(document.file_name, base64.b64decode(document.file))],
            subtype_xmlid="mail.mt_note",
        )
