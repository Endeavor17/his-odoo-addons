# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Interrupteur de mise en service : sans lui, les tests de his_purchase
    # (post_install) et un demarrage sans Finance bloqueraient toute commande.
    his_finance_confirms = fields.Boolean(
        string="Finance Confirms Purchase Orders",
        default=True,
        help="Buyers send orders to Finance, which alone confirms them, once the supplier file is validated.",
    )
    # Seuils de la grille de delegation (2026-12-09), en devise de la societe.
    his_director_quote_threshold = fields.Monetary(
        string="Director Approves Quotes From",
        currency_field="currency_id",
        default=100_000,
        help="Excluding tax. From this amount the executive director approves the chosen quote.",
    )
    his_finance_head_order_threshold = fields.Monetary(
        string="Finance Head Confirms Orders From",
        currency_field="currency_id",
        default=1_000_000,
        help="Excluding tax. From this amount only the Finance Head confirms a purchase order.",
    )
    his_payment_cosign_threshold = fields.Monetary(
        string="Director Co-Signs Payments From",
        currency_field="currency_id",
        default=1_000_000,
        help="Including tax, measured on the bill. From this amount the executive director co-signs the payment.",
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_finance_confirms = fields.Boolean(related="company_id.his_finance_confirms", readonly=False)
    his_director_quote_threshold = fields.Monetary(related="company_id.his_director_quote_threshold", readonly=False)
    his_finance_head_order_threshold = fields.Monetary(
        related="company_id.his_finance_head_order_threshold", readonly=False
    )
    his_payment_cosign_threshold = fields.Monetary(related="company_id.his_payment_cosign_threshold", readonly=False)
