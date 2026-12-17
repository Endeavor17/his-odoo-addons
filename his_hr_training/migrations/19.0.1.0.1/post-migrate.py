def migrate(cr, version):
    """Le rapport deja genere devient le fichier du champ a groupes : il n'est plus une piece jointe de la session."""
    cr.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'event_event' AND column_name = 'his_report_attachment_id'"
    )
    if not cr.fetchone():
        return
    cr.execute(
        """
        UPDATE event_event e SET his_report_file_name = a.name
          FROM ir_attachment a WHERE a.id = e.his_report_attachment_id
        """
    )
    cr.execute(
        """
        UPDATE ir_attachment a SET res_model = 'event.event', res_id = e.id, res_field = 'his_report_file'
          FROM event_event e WHERE a.id = e.his_report_attachment_id
        """
    )
