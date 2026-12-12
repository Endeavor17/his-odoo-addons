import base64

from odoo import http
from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.http import request

from ..models.his_acad_import import _faculty_affairs_user

MAX_PIECE = 5 * 1024 * 1024
# The file is checked by its first bytes AND its extension; it is stored under our own name.
SIGNATURES = {b"%PDF": ("pdf",), b"\xff\xd8\xff": ("jpg", "jpeg"), b"\x89PNG\r\n\x1a\n": ("png",)}
# The teacher sees a contract once Faculty Affairs sent it (R5-14).
VISIBLE_STATES = ("documents", "complete", "convened", "signing", "signed", "copies", "notified", "handed")
UPLOAD_STATES = ("missing", "rejected")


class TeacherPortal(CustomerPortal):
    """The teacher's space (R5-14): their sheets, contracts and pieces. Everything is read in
    sudo after checking that the record belongs to the logged-in person; no portal ACL."""

    def _his_person(self):
        user = request.env.user
        person = request.env["his.person"].sudo().search([("partner_id", "=", user.partner_id.id)], limit=1)
        # A staff member who teaches: core links their login to the employee's work contact.
        return person or user.sudo().employee_ids.person_id[:1]

    def _his_records(self):
        person = self._his_person()
        Contract = request.env["his.acad.contract"].sudo()
        if not person:
            return person, request.env["his.acad.sheet"].sudo(), Contract, request.env["his.hr.document"].sudo()
        sheets = request.env["his.acad.sheet"].sudo().search([("person_id", "=", person.id), ("state", "=", "sent")])
        contracts = Contract.search([("person_id", "=", person.id), ("state", "in", VISIBLE_STATES)])
        pieces = (
            request.env["his.hr.document"]
            .sudo()
            .search([("employee_id", "in", contracts.employee_id.ids), ("type_id.his_academic", "=", True)])
        )
        return person, sheets, contracts, pieces

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "teaching_count" in counters:
            _person, sheets, contracts, _pieces = self._his_records()
            values["teaching_count"] = len(sheets) + len(contracts)
        return values

    @http.route("/my/teaching", type="http", auth="user", website=True, multilang=False)
    def his_teaching(self, **kw):
        person, sheets, contracts, pieces = self._his_records()
        values = self._prepare_portal_layout_values()
        values.update(
            {
                "page_name": "teaching",
                "person": person,
                "sheets": sheets,
                "contracts": contracts,
                "pieces": pieces,
                "upload_states": UPLOAD_STATES,
                "message": kw.get("message"),
            }
        )
        return request.render("his_hr_academic.portal_teaching", values)

    def _his_own(self, record):
        person = self._his_person()
        return person and record.exists() and record.person_id == person

    @http.route("/my/teaching/contract/<int:contract_id>/pdf", type="http", auth="user", website=True, multilang=False)
    def his_teaching_contract_pdf(self, contract_id, **kw):
        contract = request.env["his.acad.contract"].sudo().browse(contract_id)
        if not self._his_own(contract) or contract.state not in VISIBLE_STATES:
            raise request.not_found()
        pdf = contract.pdf_id
        if not pdf:
            raise request.not_found()
        return request.make_response(
            base64.b64decode(pdf.datas),
            headers=[("Content-Type", "application/pdf"), ("Content-Disposition", http.content_disposition(pdf.name))],
        )

    @http.route(
        "/my/teaching/piece/<int:doc_id>", type="http", auth="user", methods=["POST"], website=True, multilang=False
    )
    def his_teaching_piece(self, doc_id, file=None, **kw):
        doc = request.env["his.hr.document"].sudo().browse(doc_id)
        person = self._his_person()
        if (
            not person
            or not doc.exists()
            or not doc.type_id.his_academic
            or doc.employee_id.person_id != person
            or doc.state not in UPLOAD_STATES
        ):
            raise request.not_found()
        contract = (
            request.env["his.acad.contract"]
            .sudo()
            .search(
                [("employee_id", "=", doc.employee_id.id), ("state", "in", VISIBLE_STATES)], order="id desc", limit=1
            )
        )
        if not contract:
            raise request.not_found()
        data = file.read(MAX_PIECE + 1) if hasattr(file, "read") else b""
        name = (getattr(file, "filename", "") or "").lower()
        ext = next((exts for sig, exts in SIGNATURES.items() if data.startswith(sig)), ())
        if not data or len(data) > MAX_PIECE or not ext or not name.endswith(tuple("." + e for e in ext)):
            return request.redirect("/my/teaching?message=bad_file")
        doc.write({"file": base64.b64encode(data), "file_name": f"piece_{doc.id}.{ext[0]}", "state": "uploaded"})
        fa = _faculty_affairs_user(request.env)
        if fa:
            contract.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=fa.id,
                summary=fa._his_lang_env()._(
                    "Check the piece sent by %(teacher)s: %(piece)s",
                    teacher=contract.teacher_name,
                    piece=doc.type_id.name,
                ),
            )
        return request.redirect("/my/teaching?message=uploaded")
