from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.his_acad_need import check_group
from ..models.his_acad_pay import COLLECTABLE, FLAT_KINDS, FLAT_TARGETS
from ..models.his_person import TEACHER_TYPES, check_payee, own_persons

# R6-9: amounts proposed by kind (spec 10), editable; HR has not given the domain head's yet.
FLAT_AMOUNTS = {"specialty_head": 120000.0, "module_lead": 8000.0}


class HisAcadPayFlatWizard(models.TransientModel):
    _name = "his.acad.pay.flat.wizard"
    _description = "Add a Flat Fee"

    run_id = fields.Many2one("his.acad.pay.run", required=True)
    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "in", TEACHER_TYPES)]
    )
    flat_kind = fields.Selection(FLAT_KINDS, string="Flat Fee", required=True)
    flat_faculty_id = fields.Many2one("his.faculty", string="Domain")
    flat_specialty_id = fields.Many2one("his.academic.specialty", string="Specialty")
    flat_module_id = fields.Many2one("his.academic.module", string="Module")
    amount = fields.Float(string="Amount (DA)", compute="_compute_amount", store=True, readonly=False)

    @api.depends("flat_kind")
    def _compute_amount(self):
        for wizard in self:
            wizard.amount = FLAT_AMOUNTS.get(wizard.flat_kind, 0.0)

    def _designation(self):
        """The line's target and the key that pays it once: per semester for a module, per academic
        year for a specialty or a domain, whoever holds it."""
        name = FLAT_TARGETS.get(self.flat_kind)
        if not name:
            return {}
        target, semester = self[name], self.run_id.semester_id
        if not target:
            raise UserError(_("Say which domain, specialty or module this bonus is for."))
        period = semester.name if self.flat_kind == "module_lead" else semester.academic_year
        key = f"{self.run_id.company_id.id}|{self.flat_kind}|{target.id}|{period}"
        same_period = (
            ("run_id.semester_id", "=", semester.id)
            if self.flat_kind == "module_lead"
            else ("run_id.semester_id.academic_year", "=", semester.academic_year)
        )
        # A fee entered before 2026-12-22 names no target: the same teacher is not paid again.
        old = [
            "&",
            ("flat_key", "=", False),
            "&",
            ("flat_kind", "=", self.flat_kind),
            "&",
            ("person_id", "=", self.person_id.id),
            "&",
            ("company_id", "=", self.run_id.company_id.id),
            same_period,
        ]
        paid = self.env["his.acad.pay.line"].sudo().search(["|", ("flat_key", "=", key), *old], limit=1)
        if paid:
            raise UserError(
                _(
                    "%(designation)s is already paid to %(teacher)s in %(run)s.",
                    designation=paid.subject_label,
                    teacher=paid.person_id.name,
                    run=paid.run_id.name,
                )
            )
        return {name: target.id, "flat_key": key}

    def action_add(self):
        self.ensure_one()
        check_group(self.env, "hr")
        if self.amount <= 0:
            raise UserError(_("A flat fee is more than 0 DA."))
        check_payee(self.person_id)
        if self.person_id in own_persons(self.env):
            raise UserError(_("You cannot add a fee for yourself: another Faculty Affairs officer does it."))
        self.run_id.check_access("read")
        self.run_id._his_check_state(*COLLECTABLE)
        self.env["his.acad.pay.line"].sudo().create(
            {
                "run_id": self.run_id.id,
                "person_id": self.person_id.id,
                "kind": "flat",
                "flat_kind": self.flat_kind,
                **self._designation(),
                "amount": self.amount,
            }
        )
        self.run_id._his_log("Flat fee added", reason=f"{self.person_id.name}: {self.amount:g} DA")
        return {"type": "ir.actions.act_window_close"}
