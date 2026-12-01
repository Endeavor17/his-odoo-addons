from odoo import api, models


class ReportLeaveRegister(models.AbstractModel):
    _name = "report.his_hr_leave.report_leave_register"
    _description = "Legal Leave Register"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizards = self.env["his.hr.leave.register"].browse(docids)
        wizard = wizards[:1]
        leaves = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("state", "=", "validate"),
                    ("request_date_from", "<=", wizard.date_to),
                    ("request_date_to", ">=", wizard.date_from),
                    ("employee_company_id", "=", (wizard.company_id or self.env.company).id),
                ],
                order="employee_id, request_date_from",
            )
        )
        return {"doc_ids": docids, "doc_model": "his.hr.leave.register", "docs": wizards, "leaves": leaves}
