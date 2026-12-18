# Part of Odoo. See LICENSE file for full copyright and licensing details.


def uninstall_hook(env):
    # Les parametres crees par res.config.settings n'ont pas d'XML id : ils survivraient au module.
    env["ir.config_parameter"].sudo().search([("key", "=like", "his_mascot.%")]).unlink()
