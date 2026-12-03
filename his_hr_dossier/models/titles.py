import datetime

from odoo.tools import format_date


def his_title(record, label, *parts):
    """Titre d'un enregistrement sans champ nom (objet des courriels, fil d'Ariane) :
    « Libelle : a, b ». Les dates au format de la langue du lecteur ; les noms lus
    en sudo, pour qu'un lecteur limite n'echoue pas sur un titre."""
    shown = []
    for part in parts:
        if isinstance(part, datetime.date):
            part = format_date(record.env, part)
        elif hasattr(part, "_name"):
            part = part.sudo().display_name
        if part:
            shown.append(str(part))
    return "%s: %s" % (label, ", ".join(shown)) if shown else label
