from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group

# Changes only through the buttons (sudo).
BATCH_PROTECTED = {"name", "kind", "state", "sent_on", "returned_on", "contract_ids", "attestation_ids"}
# R8-8: the state an item waits in before the director, per kind.
READY = {"contracts": "convened", "attestations": "checked"}


class HisAcadBatch(models.Model):
    """2.10: contracts taken to the Academic Affairs director in one batch, signed and
    brought back (R5-15); attestations the same way (R8-8), never mixed in one batch."""

    _name = "his.acad.batch"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Signing Batch"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    kind = fields.Selection(
        [("contracts", "Contracts"), ("attestations", "Attestations")],
        default="contracts",
        required=True,
        readonly=True,
    )
    contract_ids = fields.One2many("his.acad.contract", "batch_id", string="Contracts", readonly=True)
    attestation_ids = fields.One2many("his.acad.attestation", "batch_id", string="Attestations", readonly=True)
    sent_on = fields.Date(string="Sent to the Director On", readonly=True, copy=False)
    returned_on = fields.Date(readonly=True, copy=False)
    state = fields.Selection(
        [("draft", "Draft"), ("sent", "With the Director"), ("returned", "Returned")],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        check_group(self.env, "hr")
        if not self.env.su and any(set(vals) & (BATCH_PROTECTED - {"kind"}) for vals in vals_list):
            raise AccessError(_("This step changes through its buttons only."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].sudo().next_by_code("his.acad.batch") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and set(vals) & BATCH_PROTECTED:
            raise AccessError(_("This step changes through its buttons only."))
        return super().write(vals)

    def _his_check_state(self, state):
        if self.filtered(lambda b: b.state != state):
            raise UserError(_("This step does not apply to a batch in this state."))

    def _his_items(self):
        self.ensure_one()
        return self.contract_ids if self.kind == "contracts" else self.attestation_ids

    def _his_check_no_open_change(self):
        """Spec 2026-12-17: the director signs the contract a teacher answered, never one a change
        offer may still alter."""
        Sheet = self.env["his.acad.sheet"].sudo()
        for contract in self.contract_ids.sudo():
            change = Sheet.search(
                [
                    ("source", "=", "change"),
                    ("person_id", "=", contract.person_id.id),
                    ("semester_id", "=", contract.semester_id.id),
                    ("state", "=", "sent"),  # only an offer the teacher can answer at any moment
                ],
                limit=1,
            )
            if change:
                raise UserError(
                    _(
                        "%(teacher)s has a change offer waiting for the answer (%(offer)s): wait for it, or use Take Back and Correct on the offer.",
                        teacher=contract.person_name,
                        offer=change.offer_number or change.name,
                    )
                )

    def action_send(self):
        check_group(self.env, "hr")
        self._his_check_state("draft")
        for batch in self:
            items = batch._his_items()
            if not items:
                if batch.kind == "contracts":
                    raise UserError(_("Add the convened contracts to the batch first."))
                raise UserError(_("Add the checked attestations to the batch first."))
            if batch.kind == "contracts":
                batch._his_check_no_open_change()
            if items.filtered(lambda i, ready=READY[batch.kind]: i.state != ready):
                if batch.kind == "contracts":
                    raise UserError(_("Only convened contracts go to the director: take the others out of the batch."))
                raise UserError(_("Only checked attestations go to the director: take the others out of the batch."))
            if batch.kind == "contracts":
                items._his_check_hand_signed()
            batch.sudo().write({"state": "sent", "sent_on": fields.Date.today()})
            items.sudo().state = "signing"
            batch.env["his.acad.step"]._his_log(batch, "Sent to the director")
            items._his_log("Sent for signature", decision="done", reason=batch.name)
            director = (
                self.env.ref("his_hr_academic.group_acad_director")
                .sudo()
                .all_user_ids.filtered(lambda u: u.active and not u.share)[:1]
            )
            if director:
                env = director._his_lang_env()
                summary = (
                    env._(
                        "Sign the %(count)s teaching contracts of batch %(batch)s", count=len(items), batch=batch.name
                    )
                    if batch.kind == "contracts"
                    else env._(
                        "Sign the %(count)s teaching attestations of batch %(batch)s",
                        count=len(items),
                        batch=batch.name,
                    )
                )
                batch.sudo().activity_schedule("mail.mail_activity_data_todo", user_id=director.id, summary=summary)
        return True

    def action_return(self):
        """The director brings the batch back signed."""
        check_group(self.env, "director")
        self._his_check_state("sent")
        today = fields.Date.today()
        for batch in self:
            batch.sudo().write({"state": "returned", "returned_on": today})
            batch.sudo().activity_ids.action_feedback()
            signing = batch._his_items().filtered(lambda c: c.state == "signing")
            signing.sudo().write({"state": "signed", "date_signed": today})
            batch.env["his.acad.step"]._his_log(batch, "Returned signed", decision="approved")
            signing._his_log("Signed", decision="approved", reason=batch.name)
        return True
