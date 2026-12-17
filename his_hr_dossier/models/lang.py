# Langue de l'etablissement : pour qui n'a pas de langue (candidats, recrues).
# Parametre systeme his_hr.default_lang pour la changer (les tests le fixent).
HIS_DEFAULT_LANG = "fr_FR"


def his_lang(env, *codes):
    """La premiere langue installee parmi celles de la personne, sinon celle de
    l'etablissement, sinon celle de l'environnement (base sans francais)."""
    installed = {code for code, _name in env["res.lang"].get_installed()}
    default = env["ir.config_parameter"].sudo().get_param("his_hr.default_lang", HIS_DEFAULT_LANG)
    for code in (*codes, default):
        if code and code in installed:
            return code
    return env.lang or "en_US"


def his_lang_id(env, *codes):
    """Meme choix, en res.lang (questionnaires : la langue ou s'ouvre le lien)."""
    return env["res.lang"]._lang_get(his_lang(env, *codes)).id


def his_detached_mail(user, **values):
    """Valeurs d'envoi d'un courriel qui porte un lien personnel ou un document : rien dans
    l'historique de la fiche, que lisent d'autres que la destinataire. Sans fiche, une reponse
    rebondirait sur l'adresse generique : elle va a `user`, qui suit le dossier."""
    user = user.sudo()
    reply_to = user.email_formatted or user.env.company.email_formatted
    return dict(values, model=False, res_id=False, reply_to=reply_to)
