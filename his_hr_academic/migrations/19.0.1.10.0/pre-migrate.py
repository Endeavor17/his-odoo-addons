def migrate(cr, version):
    # HR, 2026-12-22: the "pieces" mail (noupdate) now says the contract is signed by hand only: the
    # update recreates it.
    cr.execute(
        """DELETE FROM mail_template WHERE id IN (SELECT res_id FROM ir_model_data
            WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_contract_sent')"""
    )
    cr.execute(
        "DELETE FROM ir_model_data WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_contract_sent'"
    )
    # The Quality role (noupdate) no longer has the juries and projects: same, for its description only.
    cr.execute(
        """UPDATE his_role SET description = '{"en_US": "Remarks on teachers, internship report missions.",
            "fr_FR": "Remarques sur les enseignants, missions de rapports de stage."}'
            WHERE id IN (SELECT res_id FROM ir_model_data
                          WHERE module = 'his_hr_academic' AND name = 'role_acad_quality')"""
    )
