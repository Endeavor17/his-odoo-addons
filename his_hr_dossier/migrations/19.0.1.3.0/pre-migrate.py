def migrate(cr, version):
    # L'unicite (salarie, type) devient un index partiel : la contrainte de la
    # 19.0.1.2.0 bloquerait sinon la deuxieme piece d'un type repete.
    cr.execute("ALTER TABLE his_hr_document DROP CONSTRAINT IF EXISTS his_hr_document_employee_type_uniq")
