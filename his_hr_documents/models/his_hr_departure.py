from odoo import _, fields, models
from odoo.exceptions import UserError

from .his_hr_doc_mixin import fsi, ltr, ref_ar

CERTIFICATE = "his_hr_documents.report_work_certificate"
CLEARANCE = "his_hr_documents.report_departure_clearance"


class HisHrDeparture(models.Model):
    """HR's forms of a departure: the clearance (D9, numbered at registration, printed for the departments'
    signatures) and the work certificate (D4, numbered when the departure becomes effective, handed over on
    paper: spec 9.8)."""

    _name = "his.hr.departure"
    _inherit = ["his.hr.departure", "his.hr.doc.mixin"]

    his_clearance_ref = fields.Char(string="Clearance Reference", readonly=True, copy=False)
    his_clearance_date = fields.Date(string="Clearance Dated", readonly=True, copy=False)
    his_certificate_ref = fields.Char(string="Work Certificate Reference", readonly=True, copy=False)

    # D4 fields (French). The personal ones: HR Administration only (IT and managers read the departure; the
    # print reads as the system).
    his_doc_ref_label = fields.Char(compute="_compute_his_doc_certificate")
    his_doc_employee = fields.Char(compute="_compute_his_doc_certificate")
    his_doc_birth_date = fields.Char(compute="_compute_his_doc_certificate", groups="his_hr_dossier.group_hr_admin")
    his_doc_birth_place = fields.Char(compute="_compute_his_doc_certificate", groups="his_hr_dossier.group_hr_admin")
    his_doc_ssnid = fields.Char(compute="_compute_his_doc_certificate", groups="his_hr_dossier.group_hr_admin")
    his_doc_home = fields.Char(compute="_compute_his_doc_certificate", groups="his_hr_dossier.group_hr_admin")
    his_doc_start_date = fields.Char(compute="_compute_his_doc_certificate")
    his_doc_end_date = fields.Char(compute="_compute_his_doc_certificate")
    his_doc_job = fields.Char(compute="_compute_his_doc_certificate")
    # D9 fields.
    his_doc_ref_ar = fields.Char(compute="_compute_his_doc_clearance")
    his_doc_exit_date = fields.Char(compute="_compute_his_doc_clearance")
    his_doc_date = fields.Char(compute="_compute_his_doc_clearance")
    his_doc_assets = fields.Char(compute="_compute_his_doc_clearance")

    def _compute_his_doc_certificate(self):
        for dep in self:
            sudo = dep.sudo()
            data = dep._his_doc_data()
            dep.his_doc_ref_label = sudo.his_certificate_ref or ""
            dep.his_doc_employee = sudo.employee_id.name or ""
            dep.his_doc_birth_date = self._his_doc_day(data["birth_date"])
            dep.his_doc_birth_place = data["birth_place"] or ""
            dep.his_doc_ssnid = data["ssnid"] or ""
            dep.his_doc_home = data["home"]
            dep.his_doc_start_date = self._his_doc_day(data["start_date"])
            dep.his_doc_end_date = self._his_doc_day(sudo.effective_date)
            dep.his_doc_job = data["job"] or ""

    def _compute_his_doc_clearance(self):
        for dep in self:
            sudo = dep.sudo()
            dep.his_doc_ref_ar = ref_ar(sudo.his_clearance_ref)
            dep.his_doc_exit_date = ltr(self._his_doc_day(sudo.effective_date))
            dep.his_doc_date = ltr(self._his_doc_day(sudo.his_clearance_date))
            # The assets the manager checks back (the checklist): the manager's row of the form.
            assets = sudo.line_ids.filtered(lambda line: line.kind == "asset").mapped("name")
            dep.his_doc_assets = "، ".join(fsi(name) for name in assets)

    # --- Register numbers -------------------------------------------------------------

    def action_register(self):
        drafts = self.filtered(lambda d: d.state == "draft")
        res = super().action_register()
        today = fields.Date.context_today(self)
        for dep in drafts.sudo().filtered(lambda d: d.state == "in_progress" and not d.his_clearance_ref):
            dep.write({"his_clearance_ref": dep._his_doc_take_ref(today, required=False), "his_clearance_date": today})
        return res

    def _his_make_effective(self):
        if not self.his_certificate_ref:
            self.sudo().his_certificate_ref = self._his_doc_take_ref(self.effective_date, required=False)
        return super()._his_make_effective()

    # --- Work certificate (D4) ---------------------------------------------------------

    def _his_certificate_report(self):
        return CERTIFICATE

    def _his_letter(self, name, report):
        if report != CERTIFICATE:
            return super()._his_letter(name, report)
        # Spec 9.8: it carries personal data and the leaver's login ends that day: printed and handed over (the
        # signed paper scan closes the acknowledgement), filed as a restricted copy the employee sees.
        ack = self.env["his.hr.acknowledgement"]._his_request(self, name, report, self.employee_id, send_link=False)
        employee = self.sudo().employee_id
        self.env["his.hr.document"].sudo().create(
            {
                "employee_id": employee.id,
                "type_id": self.env.ref("his_hr_documents.doc_type_work_certificate").id,
                "file": ack.sudo().document,
                "file_name": "%s - %s.pdf" % (name, employee.name),
                "state": "accepted",
            }
        )
        return ack

    # --- Clearance (D9) ------------------------------------------------------------------

    def action_his_print_clearance(self):
        self.ensure_one()
        if not self.sudo().his_clearance_date:
            raise UserError(_("The clearance form is printed once the departure is started."))
        return self.env.ref(CLEARANCE).report_action(self, config=False)
