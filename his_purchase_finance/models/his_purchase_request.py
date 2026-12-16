# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Decisions sur la demande d'achat, inscrites au journal des etapes."""

from odoo import api, fields, models

from .common import is_finance_staff


class HisPurchaseRequest(models.Model):
    _inherit = "his.purchase.request"

    his_is_purchasing = fields.Boolean(string="Purchasing Team", compute="_compute_his_is_purchasing")

    @api.depends_context("uid")
    def _compute_his_is_purchasing(self):
        # Le directeur decide des investissements, quel que soit son autre groupe.
        self.his_is_purchasing = self._his_is_purchasing() or self.env.user.has_group(
            "his_purchase.group_purchase_director"
        )

    def _his_is_purchasing(self):
        # Le groupe Finance implique Utilisateur Achats (droits de lecture) sans etre l'equipe achats.
        return self.env.su or (super()._his_is_purchasing() and not is_finance_staff(self.env.user))

    def action_approve(self):
        Step = self.env["his.purchase.step"]
        for request in self:
            Step._his_check("request_approved", request)
        res = super().action_approve()
        for request in self.filtered(lambda r: r.approved_by_id == self.env.user):
            Step._his_log("request_approved", request, decision="approved")
        return res

    def _his_reject(self, reason):
        res = super()._his_reject(reason)
        for request in self:
            self.env["his.purchase.step"]._his_log("request_approved", request, decision="rejected", reason=reason)
        return res

    def _his_hold(self, reason):
        res = super()._his_hold(reason)
        for request in self:
            self.env["his.purchase.step"]._his_log("request_approved", request, decision="on_hold", reason=reason)
        return res
