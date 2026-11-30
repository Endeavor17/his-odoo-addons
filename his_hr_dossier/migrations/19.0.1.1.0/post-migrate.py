def migrate(cr, version):
    """Decharges creees par la version precedente : le signataire est le salarie.
    Sans cela, signer_name reste vide et la signature par le lien est refusee."""
    cr.execute(
        """
        UPDATE his_hr_acknowledgement ack
           SET signer_name = COALESCE(ack.signer_name, emp.name),
               signer_email = COALESCE(ack.signer_email, emp.private_email, emp.work_email)
          FROM hr_employee emp
         WHERE emp.id = ack.employee_id
           AND (ack.signer_name IS NULL OR ack.signer_email IS NULL)
        """
    )
