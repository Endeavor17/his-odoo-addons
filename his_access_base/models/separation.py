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

FINANCE = "his_purchase_finance.group_finance"

# A part : l'extraction des traductions d'Odoo prendrait les noms de groupes qui suivent un _lt pour des textes.
VEND_ENCAISSE = _lt("Whoever cashes a fee is not whoever sold the admission: the payment marks the lead as won.")
ACHETE_PAIE = _lt("Whoever buys is not whoever confirms, checks or pays.")
RECOIT_PAIE = _lt("Whoever receives the goods is not whoever pays for them.")
CAISSE_FINANCE = _lt("Whoever runs the tills is not whoever counts them and decides on their cash gaps.")
REPAS_CAISSE = _lt("Whoever corrects meal credits is not whoever sells at a till.")
PREPARE_PAIE = _lt("Whoever prepares teacher pay is not whoever pays it.")
PREPARE_SIGNE = _lt("Whoever prepares teacher contracts is not whoever signs them.")
MISSION_PAIE = _lt("Whoever enters teacher missions is not whoever pays them.")
CONTROLE = _lt("The controller checks the work of others: this role is held with no operating role.")

SEPARATION_DES_TACHES = [
    ("his_admission.group_his_finance", "his_crm_pipeline.group_admissions_conseiller", VEND_ENCAISSE),
    # Decision du 2026-12-16.
    ("purchase.group_purchase_manager", FINANCE, ACHETE_PAIE),
    ("stock.group_stock_user", FINANCE, RECOIT_PAIE),
    ("point_of_sale.group_pos_manager", FINANCE, CAISSE_FINANCE),
    ("his_meal_management.group_meal_officer", "point_of_sale.group_pos_user", REPAS_CAISSE),
    ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_finance", PREPARE_PAIE),
    ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_director", PREPARE_SIGNE),
    ("his_hr_academic.group_acad_quality", "his_hr_academic.group_acad_finance", MISSION_PAIE),
]
# Le controleur ne tient aucun des metiers qu'il relit.
SEPARATION_DES_TACHES += [
    ("his_control.group_controller", metier, CONTROLE)
    for metier in (
        "purchase.group_purchase_user",
        "account.group_account_invoice",
        "stock.group_stock_user",
        "point_of_sale.group_pos_user",
        "his_meal_management.group_meal_officer",
        "hr.group_hr_user",
        "his_hr_dossier.group_hr_attendance",
        "his_hr_academic.group_acad_hr",
        "his_hr_academic.group_acad_finance",
        "his_hr_academic.group_acad_quality",
        "base.group_erp_manager",
    )
]

# Un interim de la Finance par les Achats reste permis (grille du 2026-12-09) : chaque dossier y
# refuse deja deux etapes a la meme personne. Les roles permanents, eux, ne se cumulent pas.
PERMIS_EN_INTERIM = {
    ("purchase.group_purchase_manager", FINANCE),
    ("stock.group_stock_user", FINANCE),
}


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
    """Pour un interim : les groupes que le compte tiendrait, remplacement compris."""
    for pair, motif in pairs_held(env, groups).items():
        if pair not in held_before and pair not in PERMIS_EN_INTERIM:
            _refuse(env, user, motif)


def _permanents(user):
    """Les groupes du compte sans ceux qu'un interim en cours lui prete."""
    if not user.env["his.standin"]._his_groups_for(user):
        return user.group_ids
    return (user.group_ids - user.role_ids_du_poste) | user.employee_ids[:1].job_id._his_groupes_du_poste()


def holders(env):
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
            if (xmlid_a, xmlid_b) in PERMIS_EN_INTERIM:
                users = users.filtered(lambda u, pair=(xmlid_a, xmlid_b): pair in pairs_held(env, _permanents(u)))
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
    before = holders(env)
    yield
    for key, motif in holders(env).items():
        if key not in before:
            _refuse(env, key[0], motif)
