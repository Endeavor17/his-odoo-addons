# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "MDM Produits, Stock & POS - Groupe HIS-HTC-IRA",
    "version": "19.0.1.9.3",
    "category": "Inventory/Inventory",
    "summary": "Gouvernance du catalogue produit, structure multi-points de vente et valorisation",
    "description": """
Traduit en contraintes serveur et en donnees versionnees le MDM Produits/Stock/POS
du Groupe HIS-HTC-IRA (reference unique, categorie feuille, eligibilite des attributs,
tracabilite par categorie, valorisation FIFO/CUMP, motifs de perte, 3 points de vente).

Aucune reprise de donnees : les regles ne s'appliquent qu'aux creations et
modifications posterieures a l'installation.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "stock",
        "stock_account",
        "product_expiry",
        "point_of_sale",
        # Les noms de chaque caisse viennent des postes (MDM des roles) : la
        # connexion par employe de pos_hr, et les roles metier.
        "pos_hr",
        "his_access_base",
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/pos_till_rules.xml",
        "security/his_company_rules.xml",
        "data/ir_sequence_data.xml",
        "data/mdm_bind_data.xml",
        "data/product_category_data.xml",
        "data/product_attribute_data.xml",
        "data/stock_location_data.xml",
        "data/stock_route_data.xml",
        "data/stock_scrap_reason_data.xml",
        "data/pos_category_data.xml",
        "data/pos_config_data.xml",
        "views/mdm_views.xml",
        "views/his_inventaire_annuel_views.xml",
        "views/pos_config_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "his_stock_mdm/static/src/app/*.js",
        ],
    },
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "installable": True,
}
