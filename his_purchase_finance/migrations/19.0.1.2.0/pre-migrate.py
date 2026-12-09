# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le groupe Responsable Finance passe de his_pos_finance a his_purchase_finance.

On renomme son identifiant avant le chargement des donnees : le groupe existant
et ses membres sont repris tels quels, rien n'est recree ni supprime.
"""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_model_data SET module = 'his_purchase_finance'
         WHERE module = 'his_pos_finance' AND name = 'group_finance_head'
           AND NOT EXISTS (
               SELECT 1 FROM ir_model_data WHERE module = 'his_purchase_finance' AND name = 'group_finance_head'
           )
        """
    )
