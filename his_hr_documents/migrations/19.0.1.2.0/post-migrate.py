from odoo import SUPERUSER_ID, api

# The leave types are his_hr_leave's / his_hr_time's noupdate records: the data file reaches them only at the first
# install of his_hr_documents. An installed database gets HR's forms here, unless HR already chose one.
FORMS = {
    "his_hr_leave.leave_type_annual": ("report_leave_request", "report_leave_exit_annual"),
    "his_hr_leave.leave_type_unpaid": ("report_leave_request", "report_leave_exit_other"),
    "his_hr_leave.leave_type_exceptional": ("report_leave_request", "report_leave_exit_other"),
    "his_hr_time.leave_type_recovery": ("report_recovery_request", None),
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for type_xmlid, (request, exit_form) in FORMS.items():
        leave_type = env.ref(type_xmlid, raise_if_not_found=False)
        if not leave_type:
            continue
        vals = {}
        if not leave_type.his_doc_request_report_id:
            vals["his_doc_request_report_id"] = env.ref(f"his_hr_documents.{request}").id
        if exit_form and not leave_type.his_doc_report_id:
            vals["his_doc_report_id"] = env.ref(f"his_hr_documents.{exit_form}").id
        leave_type.write(vals)
