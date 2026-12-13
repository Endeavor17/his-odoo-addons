def migrate(cr, version):
    # R6-5 : les lignes FLP d'avant l'annexe 02 sont des lignes d'annexe 01.
    cr.execute("UPDATE his_acad_sheet_line SET flp_annex = '01' WHERE flp_key IS NOT NULL AND flp_annex IS NULL")
