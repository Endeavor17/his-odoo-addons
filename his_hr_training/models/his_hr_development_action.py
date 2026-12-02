from odoo import _, api, fields, models
from odoo.exceptions import UserError

KINDS = [
    ("training", "Training"),
    ("mentoring", "Mentoring"),
    ("coaching", "Coaching"),
    ("mobility", "Mobility"),
    ("other", "Other"),
]
ORIGINS = [
    ("manual", "Manual"),
    ("followup", "Follow-up"),
    ("mobility", "Mobility Refusal"),
    ("retention", "Retention Interview"),
    ("quarterly", "Quarterly Plan"),
]


class HisHrDevelopmentAction(models.Model):
    """Plan de developpement du salarie (« plan de suivi » W2-09 Δ5, Rec. 43) :
    une action, son responsable, son echeance. Une action de formation devient
    un besoin de formation."""

    _name = "his.hr.development.action"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Development Action"
    _order = "state, due_date, id"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    kind = fields.Selection(KINDS, required=True, default="training", tracking=True)
    name = fields.Char(string="Description", required=True)
    owner_id = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, tracking=True)
    due_date = fields.Date(tracking=True)
    state = fields.Selection(
        [("open", "Open"), ("done", "Done"), ("cancelled", "Cancelled")],
        default="open",
        required=True,
        readonly=True,
        tracking=True,
    )
    origin = fields.Selection(ORIGINS, default="manual", required=True, readonly=True)
    theme_id = fields.Many2one("his.hr.training.theme", string="Theme")
    need_id = fields.Many2one("his.hr.training.need", string="Training Need", readonly=True)
    reminded = fields.Boolean(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        actions = super().create(vals_list)
        for action in actions:
            if action.kind == "training" and not action.theme_id:
                raise UserError(_("Choose the training theme of %s.", action.name))
        for action in actions.filtered(lambda a: a.kind == "training"):
            action.sudo().need_id = (
                self.env["his.hr.training.need"]
                .sudo()
                .create(
                    {
                        "name": action.name,
                        "employee_id": action.employee_id.id,
                        "theme_id": action.theme_id.id,
                        "source": "development",
                        "development_action_id": action.id,
                        "company_id": action.employee_id.company_id.id or self.env.company.id,
                    }
                )
            )
        return actions

    def action_done(self):
        self.write({"state": "done"})
        self.sudo().activity_ids.action_feedback()

    def action_cancel(self):
        self.write({"state": "cancelled"})
        self.sudo().activity_ids.unlink()
        self.need_id.filtered(lambda n: n.state in ("proposed", "open")).sudo().write({"state": "cancelled"})

    @api.model
    def _his_cron_due(self, today=None):
        today = today or fields.Date.context_today(self)
        for action in self.sudo().search([("state", "=", "open"), ("due_date", "<=", today), ("reminded", "=", False)]):
            action.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=action.owner_id._his_lang_env()._(
                    "Development action due for %(employee)s: %(action)s",
                    employee=action.employee_id.name,
                    action=action.name,
                ),
                user_id=action.owner_id.id,
                date_deadline=action.due_date,
            )
            action.reminded = True
