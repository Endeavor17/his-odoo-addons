from odoo import api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.addons.his_hr_training.models.common import param
from odoo.tools import format_date

from .his_hr_qvp_answer import COLOURS


class HisHrQvpTeamResult(models.Model):
    """La photo d'une equipe a la cloture (W2-10 Δ2). Sous le minimum de
    repondants : ni score, ni couleur, ni detail par question (Loi 18-07)."""

    _name = "his.hr.qvp.team.result"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "QVP Team Result"
    _order = "month desc, department_id"

    campaign_id = fields.Many2one("his.hr.qvp.campaign", required=True, ondelete="cascade", index=True, readonly=True)
    month = fields.Date(related="campaign_id.month", store=True)
    department_id = fields.Many2one("hr.department", readonly=True)
    manager_id = fields.Many2one("hr.employee", string="Manager", readonly=True)
    invited = fields.Integer(readonly=True)
    respondents = fields.Integer(readonly=True)
    response_rate = fields.Float(string="Response Rate (%)", readonly=True)
    enough = fields.Boolean(string="Enough Answers", readonly=True)
    score = fields.Float(string="Score (%)", readonly=True, aggregator="avg")
    colour = fields.Selection(COLOURS, readonly=True)
    line_ids = fields.One2many(
        "his.hr.qvp.team.line",
        "result_id",
        string="Per Question",
        readonly=True,
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director",
    )

    _campaign_department_uniq = models.Constraint(
        "unique(campaign_id, department_id)", "One result per team and month."
    )

    @api.depends("department_id", "month")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(
                rec,
                self.env._("QVP Team Result"),
                rec.department_id,
                rec.month and format_date(self.env, rec.month, date_format="MMMM y"),
            )

    def _his_snapshot(self, campaign):
        if self.sudo().search_count([("campaign_id", "=", campaign.id)]):
            return self.browse()
        minimum = param(self.env, "qvp_min_respondents", 5)
        answers = self.env["his.hr.qvp.answer"].sudo().search([("campaign_id", "=", campaign.id)])
        results = self.browse()
        training = campaign.company_id._his_hr_user("training")
        # Les salaries sans departement forment une equipe a part, sous la meme regle du minimum.
        for department, team in answers.grouped("department_id").items():
            done = team.filtered("counted")
            enough = len(done) >= minimum
            vals = {
                "campaign_id": campaign.id,
                "department_id": department.id,
                "manager_id": department.manager_id.id,
                "invited": len(team),
                "respondents": len(done),
                "response_rate": round(len(done) / len(team) * 100, 1),
                "enough": enough,
            }
            if enough:
                score = round(sum(done.mapped("score")) / len(done), 1)
                vals.update(score=score, colour=self.env["his.hr.qvp.campaign"]._his_colour(score))
                vals["line_ids"] = self._his_question_lines(done)
            result = self.sudo().create(vals)
            results |= result
            if result.colour == "red" and department:
                # Sur le resultat, pas sur le departement que tout le personnel lit (relecture I1).
                result.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=training._his_lang_env()._(
                        "Consider managerial training for %(manager)s (team %(team)s)",
                        manager=department.manager_id.name or "-",
                        team=department.name,
                    ),
                    user_id=training.id,
                )
        return results

    def _his_question_lines(self, done):
        lines = done.user_input_id.user_input_line_ids.filtered(
            lambda ln: ln.question_id.question_type == "simple_choice"
        )
        commands = []
        for question in lines.question_id.sorted("sequence"):
            scores = lines.filtered(lambda ln, q=question: ln.question_id == q).mapped("answer_score")
            commands.append((0, 0, {"question": question.title, "average": round(sum(scores) / len(scores), 2)}))
        return commands


class HisHrQvpTeamLine(models.Model):
    _name = "his.hr.qvp.team.line"
    _description = "QVP Team Result per Question"

    result_id = fields.Many2one("his.hr.qvp.team.result", required=True, ondelete="cascade", index=True)
    question = fields.Char(readonly=True)
    average = fields.Float(string="Average (1-5)", readonly=True)
