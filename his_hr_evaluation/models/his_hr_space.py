from odoo import models


class HisHrSpace(models.TransientModel):
    _inherit = "his.hr.space"

    def _his_upcoming(self, employee, start, end):
        """Les echeances de l'evaluation, cherchees avec les droits de la personne : son
        auto-evaluation, ou l'evaluation qu'elle doit rendre. Aucune autre etape n'apparait."""
        items = super()._his_upcoming(employee, start, end)
        Evaluation = self.env["his.hr.evaluation"]
        mine = Evaluation.search(
            [
                ("employee_id", "=", employee.id),
                ("state", "=", "self"),
                ("campaign_id.self_deadline", ">=", start),
                ("campaign_id.self_deadline", "<=", end),
            ]
        )
        items += [
            (
                ev.campaign_id.self_deadline,
                "fa-star-half-o",
                self.env._("Self-assessment due (%s)", ev.campaign_id.name),
            )
            for ev in mine
        ]
        to_give = Evaluation.search(
            [
                ("evaluator_id", "=", self.env.uid),
                ("state", "=", "manager"),
                ("campaign_id.manager_deadline", ">=", start),
                ("campaign_id.manager_deadline", "<=", end),
            ]
        )
        items += [
            (ev.campaign_id.manager_deadline, "fa-star-half-o", self.env._("Evaluation due: %s", ev.name))
            for ev in to_give
        ]
        return items
