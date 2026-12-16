# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Deux roles qu'une meme personne ne doit pas cumuler.

Une paire de cette liste est refusee des qu'un compte la formerait : case cochee
sur l'utilisateur ou sur le groupe, role ou poste modifie, interim. Un compte
qui la tenait deja avant la regle reste modifiable : c'est ainsi qu'on la
corrige.
"""

from contextlib import contextmanager

from odoo.exceptions import ValidationError
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

SEPARATION_DES_TACHES = [
    (
        "his_admission.group_his_finance",
        "his_crm_pipeline.group_admissions_conseiller",
        _lt("Whoever cashes a fee is not whoever sold the admission: the payment marks the lead as won."),
    ),
]


def pairs_held(env, groups):
    """{paire: motif} des incompatibilites que porte cet ensemble de groupes, groupes impliques compris."""
    held = groups | groups.all_implied_ids
    found = {}
    for xmlid_a, xmlid_b, motif in SEPARATION_DES_TACHES:
        group_a = env.ref(xmlid_a, raise_if_not_found=False)
        group_b = env.ref(xmlid_b, raise_if_not_found=False)
        if group_a and group_b and group_a in held and group_b in held:
            found[xmlid_a, xmlid_b] = motif
    return found


def _refuse(env, user, motif):
    raise ValidationError(env._("%(user)s would hold two incompatible roles: %(reason)s", user=user.name, reason=motif))


def check_new_pairs(env, user, held_before, groups):
    for pair, motif in pairs_held(env, groups).items():
        if pair not in held_before:
            _refuse(env, user, motif)


def _holders(env):
    """{(compte, paire): motif} : qui cumule, groupes impliques compris ; l'administrateur est hors regle."""
    exempt = [env.ref(x, raise_if_not_found=False) for x in ("base.user_admin", "base.user_root")]
    exempt = [user.id for user in exempt if user]
    found = {}
    for xmlid_a, xmlid_b, motif in SEPARATION_DES_TACHES:
        group_a = env.ref(xmlid_a, raise_if_not_found=False)
        group_b = env.ref(xmlid_b, raise_if_not_found=False)
        if group_a and group_b:
            users = (
                env["res.users"]
                .sudo()
                .search(
                    [
                        ("all_group_ids", "in", group_a.ids),
                        ("all_group_ids", "in", group_b.ids),
                        ("active", "=", True),
                        ("share", "=", False),
                        ("id", "not in", exempt),
                    ]
                )
            )
            found.update({(user, xmlid_a, xmlid_b): motif for user in users})
    return found


@contextmanager
def separation_kept(env):
    """Autour d'une ecriture qui donne des groupes : aucun cumul nouveau, pour personne.

    Pas pendant le chargement des modules : leurs donnees cochent des groupes, et un cumul
    ancien ne doit pas arreter une mise a jour.
    """
    if not env.registry.ready:
        yield
        return
    before = _holders(env)
    yield
    for key, motif in _holders(env).items():
        if key not in before:
            _refuse(env, key[0], motif)
