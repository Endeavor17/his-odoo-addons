def migrate(cr, version):
    # A teacher who never logged in still has the password HIS made: asked for their own at the first login.
    cr.execute(
        """UPDATE res_users u SET his_password_temporary = TRUE
             FROM his_person p
            WHERE p.partner_id = u.partner_id AND p.type_personne = 'enseignant'
              AND u.share AND u.password IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM res_users_log l WHERE l.create_uid = u.id)"""
    )
