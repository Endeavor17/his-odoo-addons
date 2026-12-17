from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

NEED_STATES = [
    ("draft", "Draft"),
    ("submitted", "Submitted"),
    ("proposed", "List Proposed"),
    ("validated", "List Validated"),
    ("refused", "List Refused"),
    ("covered", "Covered"),
    ("cancelled", "Cancelled"),
]


# Changes only through the buttons (sudo): never written by hand, nor over RPC.
NEED_PROTECTED = {"state", "applicant_ids", "requester_id", "name"}
# The programme head's need, editable while it is a draft.
NEED_CONTENT = {"semester_id", "faculty_id", "specialty_id", "module_ids", "skills", "qualifications"}


def check_group(env, key):
    """The acting group of an academic step (sudo passes: buttons of other steps)."""
    if not (env.su or env.user.has_group(f"his_hr_academic.group_acad_{key}")):
        raise AccessError(_("This step is not yours to take."))


class HisAcadNeed(models.Model):
    """1.4: a programme head's teaching need, then the shortlist Faculty Affairs proposes
    and the programme head validates or refuses (with a reason)."""

    _name = "his.acad.need"
    _inherit = ["mail.thread", "his.acad.steps.mixin"]
    _description = "Teaching Need"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, tracking=True)
    faculty_id = fields.Many2one("his.faculty", string="Department", required=True, tracking=True)
    specialty_id = fields.Many2one("his.academic.specialty", string="Specialty")
    module_ids = fields.Many2many("his.academic.module", string="Modules", required=True)
    skills = fields.Text(string="Skills Sought")
    qualifications = fields.Text(string="Qualifications Required")
    requester_id = fields.Many2one(
        "res.users", string="Requested By", default=lambda self: self.env.user, readonly=True, required=True
    )
    applicant_ids = fields.Many2many(
        "hr.applicant", string="Shortlist", readonly=True, domain=[("his_is_academic", "=", True)]
    )
    state = fields.Selection(NEED_STATES, default="draft", required=True, readonly=True, tracking=True, copy=False)

    _his_reason_methods = ("action_refuse", "action_cancel")

    @api.model_create_multi
    def create(self, vals_list):
        check_group(self.env, "pedagogy")
        if not self.env.su and any(set(vals) & NEED_PROTECTED for vals in vals_list):
            raise AccessError(_("This step changes through its buttons only."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].sudo().next_by_code("his.acad.need") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & NEED_PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            if set(vals) & NEED_CONTENT:
                check_group(self.env, "pedagogy")
                if self.filtered(lambda n: n.state != "draft"):
                    raise UserError(_("A submitted need no longer changes: cancel it and enter a new one."))
        return super().write(vals)

    def _his_move(self, state, step, decision="done", reason=False):
        self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)
        self.sudo().state = state

    def _his_check_state(self, *states):
        if self.filtered(lambda n: n.state not in states):
            raise UserError(_("This need is not at the right step for this action."))

    def action_submit(self):
        check_group(self.env, "pedagogy")
        self._his_check_state("draft")
        self._his_move("submitted", "Need submitted")

    def action_open_pool(self):
        """1.4: the CV pool filtered on the need (its department or one of its modules)."""
        self.ensure_one()
        check_group(self.env, "hr")
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_academic.action_his_acad_applicants")
        action.update(
            name=_("CV Pool for %s", self.name),
            domain=[
                ("his_is_academic", "=", True),
                ("his_acad_state", "in", ("in_pool", "not_validated")),
                "|",
                ("his_acad_faculty_id", "=", self.faculty_id.id),
                ("his_acad_wish_ids.module_id", "in", self.module_ids.ids),
            ],
            context={"his_acad_need_id": self.id},
        )
        return action

    def action_propose(self):
        check_group(self.env, "hr")
        self._his_check_state("submitted", "refused")
        if self.filtered(lambda n: not n.applicant_ids):
            raise UserError(_("Shortlist at least one applicant before proposing the list."))
        self._his_move("proposed", "List proposed")

    def action_validate(self):
        check_group(self.env, "pedagogy")
        self._his_check_state("proposed")
        self._his_move("validated", "List validated", decision="approved")

    def action_refuse(self, reason=False):
        check_group(self.env, "pedagogy")
        self._his_check_state("proposed")
        self._his_move("refused", "List refused", decision="rejected", reason=reason)

    def _his_check_sheet_need(self):
        if self.filtered(lambda n: n.state not in ("validated", "covered")):
            raise UserError(_("A teaching sheet needs a validated teaching need."))

    def action_cancel(self, reason=False):
        if not (
            self.env.su or any(self.env.user.has_group(f"his_hr_academic.group_acad_{k}") for k in ("hr", "pedagogy"))
        ):
            raise AccessError(_("This step is not yours to take."))
        self._his_check_state("draft", "submitted", "proposed", "refused", "validated")
        if (
            self.env["his.acad.sheet"]
            .sudo()
            .search_count([("need_id", "in", self.ids), ("state", "=", "sent")], limit=1)
        ):
            raise UserError(_("A teacher holds an offer for this need: Faculty Affairs take it back first."))
        self._his_move("cancelled", "Need cancelled", decision="rejected", reason=reason)
        # Ses candidats retenus sans entretien retournent dans la base des CV (pas ceux
        # d'un autre besoin : le lien du candidat dit sur quel besoin il est retenu).
        for need in self.sudo():
            need.applicant_ids.filtered(
                lambda a, need=need: a.his_acad_state == "shortlisted" and a.his_acad_need_id == need
            )._his_acad_back_to_pool(need)

    def action_open_refuse(self):
        return self._his_open_reason("action_refuse", _("Refuse the List"))

    def action_open_cancel(self):
        return self._his_open_reason("action_cancel", _("Cancel the Need"))

    def _his_missing_modules(self):
        """The need's modules on no accepted sheet of the need, a dropped or replaced line counting
        for nothing (spec 2026-12-17)."""
        self.ensure_one()
        accepted = self.env["his.acad.sheet"].sudo().search([("need_id", "=", self.id), ("state", "=", "accepted")])
        return self.module_ids - accepted.line_ids.filtered(lambda line: not line.drop_state).module_id

    def _his_check_covered(self):
        """A need is covered when every one of its modules is on an accepted sheet of the need (R4-9)."""
        for need in self.filtered(lambda n: n.state == "validated"):
            if not need._his_missing_modules():
                need._his_move("covered", "Need covered")

    def _his_check_uncovered(self):
        """A dropped module reopens its need: the programme head looks for another teacher."""
        for need in self.sudo().filtered(lambda n: n.state == "covered"):
            if need._his_missing_modules():
                need._his_move("validated", "Need reopened")
