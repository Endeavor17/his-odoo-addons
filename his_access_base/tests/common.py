# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Comptes de test qui tiennent des roles incompatibles : la regle des paires se pose a cote d'eux."""

import sys
from unittest.mock import patch

from ..models import separation


def before_the_pairs():
    """Un compte qui cumulait deja avant la regle : il reste, et ce sont les dossiers qui le retiennent."""
    return patch.object(separation, "SEPARATION_DES_TACHES", [])


class EveryRoleAtOnce:
    """A mettre avant les classes de test du coeur : leur utilisateur unique recoit tous les roles.

    Il cree aussi ses articles sans famille, ce que his_stock_mdm (s'il est installe) refuse.
    """

    @classmethod
    def setUpClass(cls):
        cls.startClassPatcher(before_the_pairs())
        articles = sys.modules.get("odoo.addons.his_stock_mdm.models.product_product")
        if articles:
            cls.startClassPatcher(patch.object(articles, "STRICT_FOR_USERS", False))
        super().setUpClass()
