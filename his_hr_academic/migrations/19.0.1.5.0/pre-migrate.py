def migrate(cr, version):
    # Spec 2026-12-17: the contract is printed after the teacher's file, not before it is sent. A
    # contract generated but not sent yet goes back to "Information Checked"; its files stay attached.
    cr.execute("UPDATE his_acad_contract SET state = 'checked' WHERE state = 'generated' AND sent_on IS NULL")
    # The "pieces" mail is noupdate and said the contract was attached: the update recreates it.
    cr.execute(
        """DELETE FROM mail_template WHERE id IN (SELECT res_id FROM ir_model_data
            WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_contract_sent')"""
    )
    cr.execute(
        "DELETE FROM ir_model_data WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_contract_sent'"
    )
