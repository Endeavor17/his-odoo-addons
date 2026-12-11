from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

SOURCES = [
    ("manager", "Manager"),
    ("employee", "Employee"),
    ("job_request", "Job Request"),
    ("development", "Development Action"),
    ("skill_gap", "Skill Gap"),
    ("hr", "HR"),
]
STATES = [
    ("proposed", "Proposed"),
    ("open", "Open"),
    ("planned", "Planned"),
    ("done", "Done"),
    ("cancelled", "Cancelled"),
]
ACTIVE_STATES = ("proposed", "open", "planned")


class HisHrTrainingNeed(models.Model):
    """Un besoin de formation (W2-07 Δ1) : toutes les sources aboutissent a
    une seule liste, priorisee puis rattachee au plan."""

    _name = "his.hr.training.need"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Training Need"
    _order = "priority_rank, create_date desc"

    name = fields.Char(required=True, tracking=True)
    # Le salarie propose pour lui-meme : la fiche part de son nom. Un responsable
    # choisit la personne ou laisse vide pour un besoin de departement.
    employee_id = fields.Many2one(
        "hr.employee", index=True, tracking=True, default=lambda self: self._his_default_employee()
    )
    department_id = fields.Many2one("hr.department")
    headcount = fields.Integer(default=1)
    theme_id = fields.Many2one("his.hr.training.theme", string="Theme")
    skill_id = fields.Many2one("hr.skill", string="Skill")
    priority = fields.Selection(
        [("urgent", "Urgent"), ("high", "High"), ("normal", "Normal")], default="normal", required=True
    )
    priority_rank = fields.Integer(compute="_compute_priority_rank", store=True)
    source = fields.Selection(SOURCES, required=True, default="hr", readonly=True)
    requested_by_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    state = fields.Selection(STATES, default="open", required=True, readonly=True, tracking=True)
    plan_line_id = fields.Many2one("his.hr.training.plan.line", string="Plan Line", index="btree_not_null")
    job_request_id = fields.Many2one("his.hr.job.request", readonly=True, index="btree_not_null")
    development_action_id = fields.Many2one("his.hr.development.action", readonly=True, index="btree_not_null")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    note = fields.Text()

    @api.depends("priority")
    def _compute_priority_rank(self):
        ranks = {"urgent": 0, "high": 1, "normal": 2}
        for need in self:
            need.priority_rank = ranks.get(need.priority, 2)

    # --- Qui peut quoi ----------------------------------------------------------

    def _his_is_hr(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group("his_hr_dossier.group_hr_training")
            or user.has_group("his_hr_dossier.group_hr_head")
        )

    def _his_default_employee(self):
        if self._his_is_hr() or self.env.user.has_group("his_hr_dossier.group_hr_team_manager"):
            return False
        return self.env.user.employee_id

    def _his_manages(self, employee):
        return bool(employee) and employee.sudo().parent_id.user_id == self.env.user

    @api.model_create_multi
    def create(self, vals_list):
        if not self._his_is_hr():
            employees = self.env["hr.employee"].sudo()
            for vals in vals_list:
                employee = employees.browse(vals.get("employee_id"))
                if self._his_manages(employee) or (
                    not employee
                    and vals.get("department_id")
                    and self.env["hr.department"].sudo().browse(vals["department_id"]).manager_id.user_id
                    == self.env.user
                ):
                    vals.update(state="open", source="manager")
                elif employee and employee.user_id == self.env.user:
                    vals.update(state="proposed", source="employee")
                else:
                    raise AccessError(_("You can only raise training needs for yourself or your team."))
        for vals in vals_list:
            if vals.get("employee_id") and not vals.get("department_id"):
                vals["department_id"] = self.env["hr.employee"].sudo().browse(vals["employee_id"]).department_id.id
        needs = super().create(vals_list)
        needs.filtered(lambda n: n.state == "proposed")._his_ask_manager()
        return needs

    def _his_ask_manager(self):
        for need in self.sudo():
            manager = need.employee_id.parent_id.user_id.filtered("active") or need.company_id._his_hr_user("training")
            need.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=manager._his_lang_env()._(
                    "Validate the training need of %(employee)s: %(need)s",
                    employee=need.employee_id.name,
                    need=need.name,
                ),
                user_id=manager.id,
            )

    def action_validate(self):
        for need in self:
            if not (self._his_is_hr() or self._his_manages(need.employee_id)):
                raise AccessError(_("Only the employee's manager or HR Training validates a proposed need."))
            if need.state != "proposed":
                raise UserError(_("%s is not waiting for validation.", need.name))
            need.sudo().state = "open"
            need.sudo().activity_ids.action_feedback()

    def action_cancel(self):
        for need in self:
            own = need.employee_id.sudo().user_id == self.env.user and need.state == "proposed"
            if not (self._his_is_hr() or self._his_manages(need.employee_id) or own):
                raise AccessError(_("You cannot cancel this training need."))
            if need.state == "done":
                raise UserError(_("%s is done.", need.name))
            need.sudo().write({"state": "cancelled", "plan_line_id": False})
            need.sudo().activity_ids.unlink()

    def write(self, vals):
        res = super().write(vals)
        if "plan_line_id" in vals and "state" not in vals:
            for need in self.filtered(lambda n: n.state in ("open", "planned")):
                need.sudo().state = "planned" if need.plan_line_id else "open"
        return res

    # --- Ecarts de competences ---------------------------------------------------

    @api.model
    def action_refresh_skill_gaps(self):
        """Un besoin par (salarie, competence) quand le niveau atteint est sous
        celui qu'exige le poste (hr.job.skill). Lance a la preparation du plan,
        pas en continu, pour que la liste ne bouge pas sans cesse."""
        if not self._his_is_hr():
            raise AccessError(_("Only HR Training refreshes skill gaps."))
        existing = {
            (n.employee_id.id, n.skill_id.id)
            for n in self.sudo().search([("source", "=", "skill_gap"), ("state", "in", ACTIVE_STATES)])
        }
        vals_list = []
        employees = (
            self.env["hr.employee"]
            .sudo()
            .search([("job_id.job_skill_ids", "!=", False), ("his_is_vacataire", "=", False)])
        )
        for emp in employees:
            levels = {s.skill_id: s.level_progress for s in emp.current_employee_skill_ids}
            for required in emp.job_id.current_job_skill_ids:
                if levels.get(required.skill_id, -1) >= required.level_progress:
                    continue
                if (emp.id, required.skill_id.id) in existing:
                    continue
                existing.add((emp.id, required.skill_id.id))
                vals_list.append(
                    {
                        "name": _("Skill gap: %s", required.skill_id.name),
                        "employee_id": emp.id,
                        "department_id": emp.department_id.id,
                        "skill_id": required.skill_id.id,
                        "source": "skill_gap",
                        "company_id": emp.company_id.id,
                    }
                )
        self.sudo().create(vals_list)
        return len(vals_list)
