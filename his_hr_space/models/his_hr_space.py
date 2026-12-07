from babel.dates import format_date
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.his_hr_training_need import ACTIVE_STATES as NEED_ACTIVE
from odoo.exceptions import UserError
from odoo.tools.misc import get_lang

MOBILITY_OVER = ("done", "refused", "cancelled")


class HisHrSpace(models.TransientModel):
    """Mon espace : calcule pour la personne connectee a chaque visite. Un salarie
    ne lit pas hr.employee, d'ou un enregistrement temporaire plutot que sa fiche."""

    _name = "his.hr.space"
    _description = "My Space"
    # Une page laissee ouverte dans la journee doit encore repondre au clic.
    _transient_max_hours = 24

    has_employee = fields.Boolean(compute="_compute_space")
    employee_name = fields.Char(compute="_compute_space")
    employee_image = fields.Binary(compute="_compute_space")
    job_name = fields.Char(compute="_compute_space")
    department_name = fields.Char(compute="_compute_space")
    manager_name = fields.Char(compute="_compute_space")
    annual_allocated = fields.Float(compute="_compute_space")
    annual_available = fields.Float(compute="_compute_space", string="Days Available")
    pending_count = fields.Integer(compute="_compute_space", string="Requests Pending")
    activity_ids = fields.Many2many("mail.activity", compute="_compute_space", string="To Do")
    todo_count = fields.Integer(compute="_compute_space")
    qvp_label = fields.Char(compute="_compute_space")
    leave_ids = fields.Many2many("hr.leave", compute="_compute_space", string="Leave")
    need_ids = fields.Many2many("his.hr.training.need", compute="_compute_space", string="Training Needs")
    mobility_ids = fields.Many2many("his.hr.mobility.request", compute="_compute_space", string="Mobility")
    has_requests = fields.Boolean(compute="_compute_space")

    def _compute_display_name(self):
        for space in self:
            space.display_name = _("My Space")

    def _his_employee(self):
        return self.env.user.employee_id

    def _his_qvp_input(self, employee):
        answer = (
            self.env["his.hr.qvp.answer"]
            .sudo()
            .search(
                [("employee_id", "=", employee.id), ("state", "=", "invited"), ("campaign_id.state", "=", "open")],
                order="month desc",
                limit=1,
            )
        )
        return answer

    @api.depends_context("uid")
    def _compute_space(self):
        emp = self._his_employee()
        vals = {
            "has_employee": bool(emp),
            "employee_name": self.env.user.name,
            "employee_image": False,
            "job_name": False,
            "department_name": False,
            "manager_name": False,
            "annual_allocated": 0.0,
            "annual_available": 0.0,
            "pending_count": 0,
            "activity_ids": self.env["mail.activity"],
            "todo_count": 0,
            "qvp_label": False,
            "leave_ids": self.env["hr.leave"],
            "need_ids": self.env["his.hr.training.need"],
            "mobility_ids": self.env["his.hr.mobility.request"],
            "has_requests": False,
        }
        if emp:
            public = self.env["hr.employee.public"].browse(emp.id)
            Leave = self.env["hr.leave"]
            mine = [("employee_id", "=", emp.id)]
            answer = self._his_qvp_input(emp)
            qvp_label = False
            if answer:
                month = format_date(answer.month, "MMMM y", locale=get_lang(self.env).code)
                qvp_label = _("Quality of work life questionnaire, %s", month)
            annual = self.env.ref("his_hr_leave.leave_type_annual").with_context(employee_id=emp.id)
            vals.update(
                employee_name=public.name,
                employee_image=public.avatar_128,
                job_name=public.job_title or public.job_id.name,
                department_name=public.department_id.name,
                manager_name=public.parent_id.name,
                annual_allocated=annual.max_leaves,
                annual_available=annual.virtual_remaining_leaves,
                pending_count=Leave.search_count([*mine, ("state", "in", ("confirm", "validate1"))]),
                activity_ids=self.env["mail.activity"].search(
                    [("user_id", "=", self.env.uid), ("his_is_hr", "=", True)], order="date_deadline"
                ),
                qvp_label=qvp_label,
                leave_ids=Leave.search(
                    [
                        *mine,
                        "|",
                        ("state", "in", ("confirm", "validate1")),
                        "&",
                        ("state", "=", "validate"),
                        ("date_to", ">=", fields.Datetime.now()),
                    ],
                    order="date_from",
                ),
                need_ids=self.env["his.hr.training.need"].search([*mine, ("state", "in", NEED_ACTIVE)]),
                mobility_ids=self.env["his.hr.mobility.request"].search([*mine, ("state", "not in", MOBILITY_OVER)]),
            )
            vals["todo_count"] = len(vals["activity_ids"]) + (1 if answer else 0)
            vals["has_requests"] = bool(vals["leave_ids"] or vals["need_ids"] or vals["mobility_ids"])
        for space in self:
            space.update(vals)

    # --- Ouvertures -------------------------------------------------------------

    @api.model
    def action_his_open(self):
        space = self.create({})
        return {
            "type": "ir.actions.act_window",
            "name": _("My Space"),
            "res_model": self._name,
            "res_id": space.id,
            "view_mode": "form",
            "views": [(self.env.ref("his_hr_space.his_hr_space_view_form").id, "form")],
            "target": "current",
        }

    def _his_new(self, xmlid, **defaults):
        """Le formulaire vierge d'une demarche, pour soi."""
        action = self.env["ir.actions.act_window"]._for_xml_id(xmlid) if xmlid else {}
        action.update(
            {
                "type": "ir.actions.act_window",
                "view_mode": "form",
                "views": [(False, "form")],
                "target": "current",
                "res_id": False,
                "context": {"default_employee_id": self._his_employee().id, **defaults},
            }
        )
        return action

    def action_his_new_leave(self):
        action = self._his_new(None, default_holiday_status_id=self.env.ref("his_hr_leave.leave_type_annual").id)
        action.update(res_model="hr.leave", name=_("Request Leave"))
        return action

    def action_his_new_need(self):
        return self._his_new("his_hr_training.action_his_hr_training_need")

    def action_his_new_mobility(self):
        return self._his_new("his_hr_mobility.action_his_hr_mobility_request")

    def action_his_answer_qvp(self):
        answer = self._his_qvp_input(self._his_employee())
        if not answer:
            raise UserError(_("This questionnaire is closed or already answered."))
        return {"type": "ir.actions.act_url", "url": answer.user_input_id.get_start_url(), "target": "self"}
