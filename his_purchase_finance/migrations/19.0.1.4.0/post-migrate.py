# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Comptes Copy Center (310100, 381100, 601100) et comptes de classe 6 des categories de services."""

from odoo import SUPERUSER_ID, api
from odoo.addons.his_purchase_finance.hooks import setup_accounts


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env["res.company"].search([]):
        setup_accounts(env, company)
