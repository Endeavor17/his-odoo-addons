# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Nature du fournisseur remplie en SQL avant le chargement des modeles.

Laisse a l'ORM, le calcul de la nouvelle colonne declenche le controle des pieces
sur chaque fournisseur valide : un seul dossier incomplet ferait echouer la mise a jour.
"""


def migrate(cr, version):
    cr.execute("ALTER TABLE res_partner ADD COLUMN IF NOT EXISTS his_supplier_kind varchar")
    cr.execute(
        """
        UPDATE res_partner
           SET his_supplier_kind = CASE WHEN is_company THEN 'company' ELSE 'individual' END
         WHERE his_supplier_kind IS NULL
        """
    )
