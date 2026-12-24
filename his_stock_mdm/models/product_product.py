# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

from odoo import _, api, models
from odoo.exceptions import UserError, ValidationError

from .product_category import ARTICLE_CODE

# Prefixes abandonnes : l'ancienne convention de nommage (MDM section 2 et
# regle 7) et le compteur opaque INV- (remplace par les familles le 2026-12-23).
# Les fiches historiques les conservent ; plus aucune reference nouvelle ne les reutilise.
RETIRED_PREFIX = re.compile(r"^\s*(CAF|COP|RES|NET|SAN|INV)\s*-", re.IGNORECASE)

# Un utilisateur ne saisit pas de code et choisit une famille. Les tests du coeur creent leurs
# articles comme un utilisateur, sans categorie : EveryRoleAtOnce (his_access_base) le leve pour eux.
STRICT_FOR_USERS = True


class ProductProduct(models.Model):
    _inherit = "product.product"

    # --- Code article : famille + numero (BEV-0001) ---------------------------
    #
    # Odoo l'attribue d'apres la famille de la categorie, a la creation ; personne ne le
    # saisit et il ne change plus. Les scripts de reprise tournent en superutilisateur :
    # eux seuls posent un code (tools/seed/codes_articles.csv).

    @api.model_create_multi
    def create(self, vals_list):
        self._his_refuse_typed_code(vals_list)
        products = super().create(vals_list)
        # Pendant product.template.create(), la fiche n'a pas encore pose le code qu'on lui a donne :
        # c'est elle qui complete ensuite. Une variante ajoutee plus tard recoit le sien ici.
        if not self.env.context.get("his_codes_by_template"):
            products._his_assign_code()
            products.product_tmpl_id._assert_mdm_default_code()
        return products

    def write(self, vals):
        if "default_code" in vals and self._his_is_strict():
            for product in self:
                if (product.default_code or False) == (vals["default_code"] or False):
                    continue
                if product.default_code:
                    raise UserError(
                        _('The article code "%s" is permanent: it cannot be changed.', product.default_code)
                    )
                self._his_refuse_typed_code([vals])
        res = super().write(vals)
        if vals.get("default_code"):
            # Un code pose par une reprise : la famille est controlee et le compteur repart apres lui.
            self._his_assign_code()
        return res

    @api.model
    def _his_is_strict(self):
        return STRICT_FOR_USERS and not self.env.su

    @api.model
    def _his_refuse_typed_code(self, vals_list):
        if self._his_is_strict() and any(vals.get("default_code") for vals in vals_list):
            raise UserError(_("Leave the article code empty: Odoo assigns it from the product category."))

    def _his_assign_code(self):
        for product in self:
            template = product.product_tmpl_id
            family = template._his_article_family()
            code = product.default_code
            if not code and family:
                sequence = self.env["product.category"]._his_code_sequence(family)
                product.sudo().default_code = sequence.next_by_id()
            elif not code and self._his_is_strict():
                raise UserError(
                    _(
                        'Choose a category for "%s": it gives the article its family, and so its code.',
                        template.name,
                    )
                )
            elif code and (match := ARTICLE_CODE.match(code)):
                if family and match[1] != family:
                    raise ValidationError(
                        _(
                            'The article code "%(code)s" does not match the family of its category (%(family)s).',
                            code=code,
                            family=family,
                        )
                    )
                sequence = self.env["product.category"]._his_code_sequence(match[1])
                if sequence.number_next_actual <= int(match[2]):
                    sequence.number_next_actual = int(match[2]) + 1

    @api.constrains("default_code", "active")
    def _check_mdm_default_code_unique(self):
        """MDM regle 1, volet unicite.

        L'unicite est verifiee ici et non sur product.template : default_code
        est stocke sur la variante, le champ du template n'en est qu'un miroir
        (compute/inverse) qui vaut False des qu'il y a plusieurs variantes.
        Toutes les ecritures (UI, import, POS, achats) convergent donc ici.

        Le volet « obligatoire » est sur product.template : a la creation d'un
        template, la variante est creee AVANT que l'inverse _set_default_code
        ne lui propage la reference, une contrainte de presence serait donc
        toujours declenchee a tort.

        Volontairement en Python et non en contrainte SQL : la base contient
        des doublons historiques qu'on ne reprend pas (MDM section 1). Un
        UNIQUE en base echouerait a s'installer ; un @api.constrains ne se
        declenche qu'a l'ecriture, donc uniquement sur les donnees futures.
        """
        for product in self:
            if not product.active or not product.default_code:
                continue
            # Archives comprises : un code n'est jamais reattribue.
            if self.with_context(active_test=False).search_count(
                [
                    ("default_code", "=", product.default_code),
                    ("id", "!=", product.id),
                ],
                limit=1,
            ):
                raise ValidationError(
                    _(
                        'The internal reference "%s" already exists on another product. It must '
                        "be unique across the whole catalogue.",
                        product.default_code,
                    )
                )

    @api.constrains("default_code")
    def _check_mdm_retired_prefix(self):
        """MDM regle 1 bis : plus aucun code neuf dans une ancienne convention.

        @api.constrains ne se declenche qu'a l'ecriture du champ : les fiches
        historiques en CAF-/INV-... restent modifiables sur tout le reste.
        """
        for product in self:
            if product.default_code and RETIRED_PREFIX.match(product.default_code):
                raise ValidationError(
                    _(
                        'The internal reference "%s" follows a retired convention (CAF-, COP-, RES-, NET-, '
                        "SAN-, INV-). Leave the field empty: Odoo assigns a code from the product category.",
                        product.default_code,
                    )
                )
