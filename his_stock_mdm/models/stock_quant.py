# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, models
from odoo.exceptions import AccessError


class StockQuant(models.Model):
    _inherit = "stock.quant"

    # --- Separation des taches : Collaborateur compte, Manager applique -----
    #
    # _apply_inventory() est l'unique methode qui transforme un comptage en
    # mouvement de stock reel : le bouton "Appliquer", l'assistant "Tout
    # appliquer" et la remise a zero depuis le rapport y convergent. Un
    # Collaborateur (stock.group_stock_user) garde le droit de saisir
    # `inventory_quantity` (faire le comptage) ; seul un Manager peut
    # appliquer l'ecart aux livres. self.env.su bypasse le controle : une
    # consequence systeme n'est pas un geste humain a arbitrer.
    #
    # Le stock se change aussi sans comptage : quantite ecrite sur la ligne,
    # comptage applique des la creation, transfert vers un emplacement de perte.
    def _his_check_manager(self, message):
        if not (self.env.su or self.env.user.has_group("stock.group_stock_manager")):
            raise AccessError(message)

    def _his_check_count(self):
        self._his_check_manager(
            _("Only an Inventory Manager can apply a count. The difference remains visible, pending application.")
        )

    def _apply_inventory(self, date=None):
        self._his_check_count()
        return super()._apply_inventory(date=date)

    @api.model_create_multi
    def create(self, vals_list):
        comptage = {"inventory_quantity", "inventory_quantity_auto_apply"} if self._is_inventory_mode() else set()
        for vals in vals_list:
            if {"quantity", "inventory_quantity_auto_apply"} & vals.keys():
                self._his_check_count()
            elif not comptage & vals.keys():
                vals["quantity"] = 0  # un defaut personnel ou de contexte n'est pas du stock
        return super().create(vals_list)

    def write(self, vals):
        if "quantity" in vals:
            self._his_check_count()
        return super().write(vals)

    def _update_available_quantity(self, product_id, location_id, *args, **kwargs):
        # Seul passage de toute ligne de transfert, ouverte, faite ou ajoutee apres coup.
        if location_id.usage == "inventory":
            self._his_check_manager(_("Only an Inventory Manager moves stock to or from a loss location."))
        return super()._update_available_quantity(product_id, location_id, *args, **kwargs)
