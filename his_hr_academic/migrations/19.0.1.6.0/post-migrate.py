def migrate(cr, version):
    # Follow-ups of 2026-12-17: a contract not printed for signing yet no longer points to a PDF
    # printed under the old order (generated before the teacher's documents). The teacher space
    # stops offering it; "Generate" prints it again. The files stay attached as history.
    cr.execute(
        """UPDATE his_acad_contract SET pdf_id = NULL
            WHERE state IN ('checked', 'sent', 'documents', 'complete') AND pdf_id IS NOT NULL"""
    )
