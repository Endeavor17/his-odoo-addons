"""Valeurs et regles partagees par les modeles de l'evaluation annuelle."""

RATINGS = [
    ("1", "Insufficient"),
    ("2", "Needs Improvement"),
    ("3", "Meets Expectations"),
    ("4", "Exceeds Expectations"),
]
STATES = [
    ("draft", "To Launch"),
    ("self", "Self-Assessment"),
    ("manager", "Manager Evaluation"),
    ("hr", "HR Opinion"),
    ("validation", "Validation"),
    ("shared", "To Sign"),
    ("done", "Done"),
    ("cancelled", "Cancelled"),
]
OPEN_STATES = ("self", "manager", "hr", "validation")

TALENT = "his_hr_dossier.group_hr_talent"
HEAD = "his_hr_dossier.group_hr_head"
DIRECTOR = "his_hr_dossier.group_hr_director"
ADMIN = "his_hr_dossier.group_hr_admin"


def _is_own(env, ev):
    """La personne connectee est-elle la salariee evaluee ?"""
    return bool(ev.sudo().employee_id.user_id) and ev.sudo().employee_id.user_id == env.user


def _his_is_hr_on(env, ev):
    """Talent (donc la Responsable RH) sur l'evaluation d'une autre personne."""
    return env.user.has_group(TALENT) and not _is_own(env, ev)


def _his_can_validate(env, ev):
    """Responsable RH ou Directeur, jamais sur sa propre evaluation."""
    return (env.user.has_group(HEAD) or env.user.has_group(DIRECTOR)) and not _is_own(env, ev)


def _his_is_hr_admin_on(env, ev):
    return env.user.has_group(ADMIN) and not _is_own(env, ev)


def _is_evaluator(env, ev):
    return ev.sudo().evaluator_id == env.user



def _his_guard(records, keys, allowed):
    """Refuse l'ecriture (hors sudo) si un champ de `keys` n'est pas dans
    `allowed(rec)` pour chaque fiche. Les etats bougent par les boutons, en sudo."""
    from odoo.exceptions import AccessError

    if records.env.su:
        return
    keys = set(keys)
    for rec in records:
        if keys - set(allowed(rec)):
            raise AccessError(
                records.env._("This part of the annual evaluation is not yours to change at this step.")
            )
