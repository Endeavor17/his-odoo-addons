def migrate(cr, version):
    """HR-03 becomes an offer the teacher answers (2026-12-15). A sheet already sent opened its
    contract under the old rule: it counts as accepted, without an answer date."""
    cr.execute("UPDATE his_acad_sheet SET state = 'accepted' WHERE state = 'sent'")
    # The mail is noupdate and now carries the answer link: the update recreates it.
    cr.execute(
        """DELETE FROM mail_template WHERE id IN (SELECT res_id FROM ir_model_data
            WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_sheet')"""
    )
    cr.execute("DELETE FROM ir_model_data WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_sheet'")
    # The print name is translatable: its old copies stay in the other languages.
    cr.execute(
        """UPDATE ir_act_report_xml SET print_report_name = jsonb_build_object('en_US', print_report_name->>'en_US')
            WHERE report_name = 'his_hr_academic.acad_sheet'"""
    )
