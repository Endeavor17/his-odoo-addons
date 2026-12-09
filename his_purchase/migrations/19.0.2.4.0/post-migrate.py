# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Categorie d'achat des demandes existantes : un investissement est une immobilisation.

Les autres restent vides (on ne devine pas stock ou service) : seules les
nouvelles demandes l'exigent, a la soumission.
"""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE his_purchase_request SET his_purchase_category = 'fixed_assets'
         WHERE his_purchase_type = 'investment' AND his_purchase_category IS NULL
        """
    )
