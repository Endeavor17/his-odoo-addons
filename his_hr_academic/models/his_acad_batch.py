from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group

# Changes only through the buttons (sudo).
BATCH_PROTECTED = {"name", "kind", "state", "sent_on", "returned_on", "contract_ids"}


class HisAcadBatch(models.Model):
    """2.10: contracts taken to the Academic Affairs director in one batch, signed and
    brought back (R5-15). Attestations use it in PR 8."""

    _name = "his.acad.batch"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Signing Batch"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    kind = fields.Selection([("contracts", "Contracts")], default="contracts", required=True, readonly=True)
    contract_ids = fields.One2many("his.acad.contract", "batch_id", string="Contracts", readonly=True)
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

    def action_send(self):
        check_group(self.env, "hr")
        self._his_check_state("draft")
        for batch in self:
            if not batch.contract_ids:
                raise UserError(_("Add the convened contracts to the batch first."))
            if batch.contract_ids.filtered(lambda c: c.state != "convened"):
                raise UserError(_("Only convened contracts go to the director: take the others out of the batch."))
            batch.sudo().write({"state": "sent", "sent_on": fields.Date.today()})
            batch.contract_ids.sudo().state = "signing"
            batch.env["his.acad.step"]._his_log(batch, "Sent to the director")
            batch.contract_ids._his_log("Sent for signature", decision="done", reason=batch.name)
            director = (
                self.env.ref("his_hr_academic.group_acad_director")
                .sudo()
                .all_user_ids.filtered(lambda u: u.active and not u.share)[:1]
            )
            if director:
                batch.sudo().activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=director.id,
                    summary=director._his_lang_env()._(
                        "Sign the %(count)s teaching contracts of batch %(batch)s",
                        count=len(batch.contract_ids),
                        batch=batch.name,
                    ),
                )
        return True

    def action_return(self):
        """The director brings the batch back signed."""
        check_group(self.env, "director")
        self._his_check_state("sent")
        today = fields.Date.today()
        for batch in self:
            batch.sudo().write({"state": "returned", "returned_on": today})
            batch.sudo().activity_ids.action_feedback()
            signing = batch.contract_ids.filtered(lambda c: c.state == "signing")
            signing.sudo().write({"state": "signed", "date_signed": today})
            batch.env["his.acad.step"]._his_log(batch, "Returned signed", decision="approved")
            signing._his_log("Signed", decision="approved", reason=batch.name)
        return True
