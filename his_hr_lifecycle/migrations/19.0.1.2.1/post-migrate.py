def migrate(cr, version):
    """Les courriels deja envoyes avec un lien personnel quittent l'historique de leur fiche.

    Le lien de signature, de reservation, d'offre, de depot ou de formulaire vaut le geste de la
    personne : ses collegues qui lisent la fiche ne doivent pas l'y trouver. Le courriel reste.
    """
    cr.execute(
        """
        UPDATE mail_message SET model = NULL, res_id = NULL
         WHERE model IN ('his.hr.acknowledgement', 'hr.applicant', 'his.hr.hiring', 'his.hr.document')
           AND (body LIKE '%/his/hr/ack/%' OR body LIKE '%/his/hr/candidate/%'
                OR body LIKE '%/his/hr/hiring/%' OR body LIKE '%/his/acad/application/%')
        """
    )
