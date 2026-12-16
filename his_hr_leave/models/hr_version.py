from odoo import models


class HrVersion(models.Model):
    """Un changement d'horaire recale les conges a venir : une consequence, pas une decision.

    Le coeur ecrit ces conges au nom de qui change l'horaire ; ceux dont il ne
    decide pas (la direction en decide) se recalent en sudo.
    """

    _inherit = "hr.version"

    def _his_system_leave(self, leave):
        return leave.sudo() if not self.env.su and leave._his_decider_refusal() else leave

    def _update_leave_calendar(self, leave, overlapping_contracts):
        return super()._update_leave_calendar(self._his_system_leave(leave), overlapping_contracts)

    def _update_leave_state(self, leave, leaves_state, refuse_leave=False):
        return super()._update_leave_state(self._his_system_leave(leave), leaves_state, refuse_leave)

    def _create_all_new_leave(self, all_new_leave_origin, all_new_leave_vals):
        version = self
        if any(self._his_system_leave(leave).env.su for leave in all_new_leave_origin):
            version = self.sudo()
        return super(HrVersion, version)._create_all_new_leave(all_new_leave_origin, all_new_leave_vals)
