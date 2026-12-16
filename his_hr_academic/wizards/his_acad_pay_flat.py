from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.his_acad_need import check_group
from ..models.his_acad_pay import COLLECTABLE
from ..models.his_person import TEACHER_TYPES, check_payee, own_persons

# R6-9: amounts proposed by kind (spec 10), editable.
FLAT_AMOUNTS = {"specialty_head": 120000.0, "module_lead": 8000.0, "other": 0.0}


class HisAcadPayFlatWizard(models.TransientModel):
    _name = "his.acad.pay.flat.wizard"
    _description = "Add a Flat Fee"

    run_id = fields.Many2one("his.acad.pay.run", required=True)
    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "in", TEACHER_TYPES)]
    )
    flat_kind = fields.Selection(
        [
            ("specialty_head", "Specialty Head (per year)"),
            ("module_lead", "Module Lead (per semester)"),
            ("other", "Other"),
        ],
        string="Flat Fee",
        required=True,
    )
    amount = fields.Float(string="Amount (DA)", compute="_compute_amount", store=True, readonly=False)

    @api.depends("flat_kind")
    def _compute_amount(self):
        for wizard in self:
            wizard.amount = FLAT_AMOUNTS.get(wizard.flat_kind, 0.0)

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
                "amount": self.amount,
            }
        )
        self.run_id._his_log("Flat fee added", reason=f"{self.person_id.name}: {self.amount:g} DA")
        return {"type": "ir.actions.act_window_close"}
