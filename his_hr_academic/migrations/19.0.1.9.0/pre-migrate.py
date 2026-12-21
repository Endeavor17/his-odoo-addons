"""res.company.his_name_ar / his_address_ar moved to his_hr_base (spec 2026-12-21-hr-admin-documents, 9.6).

Their field xmlids go to his_hr_base: otherwise an update of his_hr_academic without his_hr_base would find
them stale and drop both columns (Odoo removes a field whose last xmlid is gone)."""

FIELDS = ("field_res_company__his_name_ar", "field_res_company__his_address_ar")


def migrate(cr, version):
    cr.execute(
        """UPDATE ir_model_data d SET module = 'his_hr_base'
            WHERE d.module = 'his_hr_academic' AND d.name IN %s
              AND NOT EXISTS (SELECT 1 FROM ir_model_data o WHERE o.module = 'his_hr_base' AND o.name = d.name)""",
        (FIELDS,),
    )
    cr.execute("DELETE FROM ir_model_data WHERE module = 'his_hr_academic' AND name IN %s", (FIELDS,))
