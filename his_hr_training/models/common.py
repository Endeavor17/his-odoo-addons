"""Reglages de la formation : des parametres systeme `his_hr.training_*`,
tous « a valider » avec la RH (spec 6.6)."""


def param(env, key, default):
    """Le parametre `his_hr.<key>`, converti au type de la valeur par defaut."""
    raw = env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key)
    if raw in (None, False, ""):
        return default
    if isinstance(default, bool):
        return raw not in ("0", "False", "false")
    if isinstance(default, int):
        return int(float(raw))
    if isinstance(default, float):
        return float(raw)
    return raw
