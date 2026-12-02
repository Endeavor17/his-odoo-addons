from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class HisHrMobilityOpinion(models.Model):
    """L'avis d'un responsable (actuel ou d'accueil) sur une demande de
    mobilite (W2-09 Δ4). Chacun n'ecrit et ne lit que le sien."""

    _name = "his.hr.mobility.opinion"
    _description = "Mobility Opinion"
    _order = "request_id, role"

    request_id = fields.Many2one("his.hr.mobility.request", required=True, ondelete="cascade", index=True)
    role = fields.Selection([("current", "Current Manager"), ("receiving", "Receiving Manager")], required=True)
    user_id = fields.Many2one("res.users", string="Manager", required=True, index=True)
    opinion = fields.Selection([("favourable", "Favourable"), ("unfavourable", "Unfavourable")], readonly=True)
    comment = fields.Text(readonly=True)
    state = fields.Selection(
        [("pending", "Pending"), ("given", "Given"), ("skipped", "Not Given")], default="pending", required=True
    )
    due_date = fields.Date()
    reminded = fields.Boolean(copy=False)
    escalated = fields.Boolean(copy=False)

    def write(self, vals):
        if not self.env.su:
            raise AccessError(_("An opinion is given through its button."))
        return super().write(vals)

    def action_give(self, opinion, comment):
        for op in self:
            if not (self.env.su or op.user_id == self.env.user):
                raise AccessError(_("Only the manager asked gives this opinion."))
            req = op.request_id.sudo()
            if op.state != "pending" or req.state != "opinions":
                raise UserError(_("This opinion is not expected any more."))
            if opinion not in ("favourable", "unfavourable") or not (comment or "").strip():
                raise UserError(_("Give a favourable or unfavourable opinion with a comment."))
            op.sudo().write({"opinion": opinion, "comment": comment, "state": "given"})
            req._his_close_tasks(op.user_id)
            if all(o.state != "pending" for o in req.opinion_ids):
                req._his_to_proposal()

    @api.model
    def _his_cron_deadlines(self, today):
        """Rappel au responsable a l'echeance, puis Talent le lendemain : aucune attente sans escalade."""
        for op in self.sudo().search([("state", "=", "pending"), ("request_id.state", "=", "opinions")]):
            req = op.request_id
            if not op.reminded and op.due_date <= today:
                req._his_task(
                    op.user_id,
                    op.user_id._his_lang_env()._("Reminder: your opinion on %s is due today", req.display_name),
                    op.due_date,
                )
                op.reminded = True
            if not op.escalated and op.due_date + timedelta(days=1) <= today:
                talent = req._his_role("talent")
                req._his_task(
                    talent,
                    talent._his_lang_env()._(
                        "%(manager)s has not given their opinion on %(name)s",
                        manager=op.user_id.name,
                        name=req.display_name,
                    ),
                )
                op.escalated = True
