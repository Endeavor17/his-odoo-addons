from odoo import fields, models

COLOURS = [("green", "Green"), ("yellow", "Yellow"), ("red", "Red")]


class HisHrQvpAnswer(models.Model):
    """Une invitation QVP et, une fois repondue, son resultat personnel.
    Sensible (Rec. 41) : Talent et la Responsable RH seulement."""

    _name = "his.hr.qvp.answer"
    _description = "QVP Answer"
    _order = "campaign_id desc, employee_id"

    campaign_id = fields.Many2one("his.hr.qvp.campaign", required=True, ondelete="cascade", index=True)
    month = fields.Date(related="campaign_id.month", store=True)
    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade", index=True)
    department_id = fields.Many2one("hr.department", string="Department at Invitation")
    # Le questionnaire brut reste ferme a tous (regle globale) : seul le code le lit, en sudo.
    user_input_id = fields.Many2one("survey.user_input", groups="base.group_system", index="btree_not_null")
    state = fields.Selection([("invited", "Invited"), ("done", "Answered")], default="invited", required=True)
    counted = fields.Boolean(help="Answered before the campaign closed: part of the team results.")
    score = fields.Float(string="Score (%)")
    colour = fields.Selection(COLOURS)
    intention = fields.Integer(string="Intention to Stay (1-5)")
    comment = fields.Text()

    _campaign_employee_uniq = models.Constraint(
        "unique(campaign_id, employee_id)", "One QVP invitation per employee and month."
    )

    def _his_record(self):
        """Questionnaire termine : score, couleur, intention de rester, commentaire."""
        intention_q = self.env.ref("his_hr_qvp.qvp_q_intention", raise_if_not_found=False)
        comment_q = self.env.ref("his_hr_qvp.qvp_q_comment", raise_if_not_found=False)
        for answer in self.sudo().filtered(lambda a: a.state == "invited"):
            inp = answer.user_input_id
            lines = inp.user_input_line_ids
            score = inp.scoring_percentage
            answer.write(
                {
                    "state": "done",
                    "counted": answer.campaign_id.state == "open",
                    "score": score,
                    "colour": self.env["his.hr.qvp.campaign"]._his_colour(score),
                    "intention": int(lines.filtered(lambda ln: ln.question_id == intention_q)[:1].answer_score or 0),
                    "comment": lines.filtered(lambda ln: ln.question_id == comment_q)[:1].value_text_box or False,
                }
            )
