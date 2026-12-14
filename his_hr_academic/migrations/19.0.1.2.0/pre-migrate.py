import logging

_logger = logging.getLogger(__name__)

PRINT_NAME = "'attestation_%s' % (object.name or '').replace('/', '-')"


def migrate(cr, version):
    """Attestation on request (2026-12-14): no missions, no "to complete", one open
    attestation per teacher and company, no academic year."""
    cr.execute("DELETE FROM his_acad_attestation_line WHERE kind = 'mission'")
    cr.execute("UPDATE his_acad_attestation SET state = 'generated' WHERE state = 'to_complete'")
    # The newest open one per teacher and company stays; the others are cancelled (out of their batch).
    cr.execute(
        """
        UPDATE his_acad_attestation a SET state = 'cancelled', batch_id = NULL
         WHERE a.state NOT IN ('handed', 'cancelled')
           AND EXISTS (SELECT 1 FROM his_acad_attestation b
                        WHERE b.person_id = a.person_id AND b.company_id = a.company_id
                          AND b.state NOT IN ('handed', 'cancelled') AND b.id > a.id)
        """
    )
    if cr.rowcount:
        _logger.info("Attestations on request: %s older open attestation(s) cancelled", cr.rowcount)
    cr.execute(
        """SELECT indexname FROM pg_indexes WHERE tablename = 'his_acad_attestation'
            AND indexname LIKE '%%one_live_per_year%%'"""
    )
    for (index,) in cr.fetchall():
        cr.execute(f'DROP INDEX IF EXISTS "{index}"')
    # Dropped columns are removed at the end of the update; until then they must accept NULL.
    cr.execute("ALTER TABLE his_acad_attestation ALTER COLUMN academic_year DROP NOT NULL")
    cr.execute("ALTER TABLE his_acad_attestation_line ALTER COLUMN kind DROP NOT NULL")
    # The handover mail is noupdate and read the removed fields: the update recreates it.
    cr.execute(
        """DELETE FROM mail_template WHERE id IN (SELECT res_id FROM ir_model_data
            WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_attestation_handed')"""
    )
    cr.execute(
        "DELETE FROM ir_model_data WHERE module = 'his_hr_academic' AND name = 'mail_template_acad_attestation_handed'"
    )
    # The print name is translatable: its old copies in every language read removed fields.
    cr.execute(
        """UPDATE ir_act_report_xml SET print_report_name = jsonb_build_object('en_US', %s)
            WHERE report_name = 'his_hr_academic.acad_attestation'""",
        [PRINT_NAME],
    )
