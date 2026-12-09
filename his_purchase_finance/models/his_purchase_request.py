# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Decisions sur la demande d'achat, inscrites au journal des etapes."""

from odoo import models


class HisPurchaseRequest(models.Model):
    _inherit = "his.purchase.request"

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
