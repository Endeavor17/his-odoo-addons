# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ProductCategory(models.Model):
    _inherit = "product.category"

    his_direct_request = fields.Boolean(
        string="Approved by the Storekeeper",
        help="The storekeeper approves their own purchase requests for the items of this category and "
        "of its subcategories; the purchasing officer is told.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        categories = super().create(vals_list)
        if any(categories.mapped("his_direct_request")):
            self._his_check_direct_right()
        return categories

    def write(self, vals):
        if not {"his_direct_request", "parent_id"} & set(vals):
            return super().write(vals)
        before = {category: category._his_is_direct_family() for category in self}
        res = super().write(vals)
        if any(category._his_is_direct_family() != direct for category, direct in before.items()):
            self._his_check_direct_right()
        return res

    def _his_check_direct_right(self):
        """Le magasinier tient souvent aussi le catalogue : il n'ouvre pas une famille a lui-meme."""
        if not (self.env.su or self.env.user.has_group("purchase.group_purchase_manager")):
            raise AccessError(_("Only the purchasing officer chooses what the storekeeper approves alone."))

    def _his_is_direct_family(self):
        """La famille, ou une de celles au-dessus, est ouverte aux demandes directes."""
        self.ensure_one()
        ancestors = self.browse(int(pk) for pk in self.parent_path.split("/") if pk)
        return any(ancestors.mapped("his_direct_request"))
