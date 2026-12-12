from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group
from .his_acad_sheet import IN_PRESENCE

KINDS = [
    ("hr04", "Teaching Contract (HR-04)"),
    ("hr05", "Campus+ Contract (HR-05)"),
    ("hr06", "Amendment (HR-06)"),
]
STATES = [
    ("created", "File Created"),
    ("checked", "Information Checked"),
    ("generated", "Contract Generated"),
    ("sent", "Contract Sent"),
    ("documents", "Documents in Progress"),
    ("complete", "File Complete"),
    ("convened", "Convened"),
    ("signing", "Being Signed"),
    ("signed", "Signed"),
    ("copies", "Copies Distributed"),
    ("notified", "Teacher Notified"),
    ("handed", "Contract Handed Over"),
    ("cancelled", "Cancelled"),
]
# Changes only through the buttons (sudo).
CONTRACT_PROTECTED = {"state", "name", "person_id", "employee_id", "semester_id", "kind", "parent_id", "line_ids"}
# A contract is cancelled before it is signed; afterwards it is a legal document.
CANCELLABLE = ("created", "checked", "generated", "sent", "documents", "complete", "convened")


class HisAcadContract(models.Model):
    """2.1-2.13: the teaching contract or amendment of one teacher for one semester,
    from the sheet lines it covers to the signed copy handed over."""

    _name = "his.acad.contract"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teaching Contract"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    person_id = fields.Many2one("his.person", string="Teacher", required=True, readonly=True, index=True)
    employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True, index=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, readonly=True)
    kind = fields.Selection(KINDS, required=True, readonly=True)
    parent_id = fields.Many2one("his.acad.contract", string="Main Contract", readonly=True, index=True)
    line_ids = fields.One2many("his.acad.sheet.line", "contract_id", string="Modules", readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    total_amount = fields.Monetary(compute="_compute_total_amount", string="Planned Amount")
    state = fields.Selection(STATES, default="created", required=True, readonly=True, tracking=True)

    _his_reason_methods = ("action_cancel",)

    @api.depends("line_ids.planned_amount")
    def _compute_total_amount(self):
        for contract in self:
            contract.total_amount = sum(contract.line_ids.mapped("planned_amount"))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("A contract is created by Odoo from the teaching sheet."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].next_by_code("his.acad.contract") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & CONTRACT_PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            check_group(self.env, "hr")
        return super().write(vals)

    def _his_log(self, step, decision="done", reason=False):
        return self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_check_state(self, *states):
        if self.filtered(lambda c: c.state not in states):
            raise UserError(_("This step does not apply to a contract in this state."))

    # --- 2.1 creation -----------------------------------------------------------------

    @api.model
    def _his_from_lines(self, lines):
        """R5-1: lines not yet covered -> main contract (HR-04 if in-presence, else HR-05) or an
        HR-06 amendment of the existing main contract. Idempotent."""
        Contract = self.sudo()
        created = Contract.browse()
        lines = lines.sudo().filtered(lambda line: not line.contract_id)
        groups = {}
        for line in lines:
            key = (line.sheet_id.person_id, line.sheet_id.semester_id)
            groups[key] = groups.get(key, line.browse()) | line
        for (person, semester), group in groups.items():
            employee = Contract._his_employee(person, semester)
            main = Contract.search(
                [
                    ("person_id", "=", person.id),
                    ("semester_id", "=", semester.id),
                    ("kind", "in", ("hr04", "hr05")),
                    ("state", "!=", "cancelled"),
                ],
                limit=1,
            )
            in_presence = group.filtered(lambda line: line.mode in IN_PRESENCE)
            if main:
                todo = [("hr06", group)]
            elif in_presence:
                todo = [("hr04", in_presence), ("hr06", group - in_presence)]
            else:
                todo = [("hr05", group)]
            for kind, chunk in todo:
                if not chunk:
                    continue
                contract = Contract.create(
                    {
                        "person_id": person.id,
                        "employee_id": employee.id,
                        "semester_id": semester.id,
                        "kind": kind,
                        "parent_id": main.id if kind == "hr06" else False,
                    }
                )
                chunk.contract_id = contract
                if kind != "hr06":
                    main = contract
                contract._his_log("File created")
                created |= contract
        return created

    @api.model
    def _his_employee(self, person, semester):
        """R5-2: the teacher's employee; created with a Vacataire version over the semester when
        the person has none. Staff who teach keep their version and contract type."""
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        vacataire = self.env.ref("his_hr_base.contract_type_dz_vacataire", raise_if_not_found=False)
        vals = {
            "contract_type_id": vacataire.id if vacataire else False,
            "contract_date_start": semester.date_start,
            "contract_date_end": semester.date_end,
        }
        employee = Employee.search([("person_id", "=", person.id)], order="active desc, id desc", limit=1)
        if not employee:
            if person.type_personne == "candidat":
                person.type_personne = "enseignant"
            return Employee.create(
                {
                    **vals,
                    "name": person.name,
                    "person_id": person.id,
                    "work_contact_id": person.partner_id.id,
                    "company_id": self.env.company.id,
                }
            )
        version = employee.version_id
        is_vacataire = not employee.active or (vacataire and version.contract_type_id == vacataire)
        if is_vacataire and (version.contract_date_end or semester.date_start) < semester.date_start:
            # Former or earlier-semester vacataire: a new version for this semester.
            if not employee.active:
                employee.action_unarchive()
            new = employee.create_version({**vals, "date_version": semester.date_start})
            new.write(vals)  # create_version returns the existing version when the date is taken
        return employee

    # --- 2.1 check, cancel ------------------------------------------------------------

    def action_check(self):
        check_group(self.env, "hr")
        self._his_check_state("created")
        for contract in self:
            missing = contract.line_ids.filtered(lambda line: line.hourly_rate <= 0)
            for line in missing:
                # Shows the rate grid's own message (grade, domain).
                self.env["his.acad.rate"]._his_hourly_rate(
                    line.rate_family, line.sheet_id.person_id.rang_academique, line.rate_domain
                )
        self.sudo().state = "checked"
        self._his_log("Information checked")
        return True

    def action_cancel(self, reason=None):
        check_group(self.env, "hr")
        if not (reason or "").strip():
            raise UserError(_("Give the reason for this decision."))
        self._his_check_state(*CANCELLABLE)
        self._his_log("Contract cancelled", decision="rejected", reason=reason)
        self.sudo().line_ids.contract_id = False
        self.sudo().state = "cancelled"
        return True

    def action_open_cancel(self):
        return self._his_open_reason("action_cancel", _("Cancel the Contract"))
