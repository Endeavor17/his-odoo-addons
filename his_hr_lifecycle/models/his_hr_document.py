from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_detached_mail, his_lang
from odoo.exceptions import ValidationError


class HisHrDocument(models.Model):
    _inherit = "his.hr.document"

    # Une piece deposee avant la signature appartient a l'embauche ; a la
    # signature elle passe au salarie et garde ce lien comme provenance.
    hiring_id = fields.Many2one("his.hr.hiring", ondelete="cascade", index="btree_not_null")

    _hiring_type_uniq = models.Constraint(
        "unique(hiring_id, type_id)", "This hiring already has a document of this type."
    )

    @api.constrains("employee_id", "hiring_id")
    def _check_owner(self):
        for doc in self:
            if not doc.employee_id and not doc.hiring_id:
                raise ValidationError(_("A document belongs to an employee or to a hiring."))

    def write(self, vals):
        res = super().write(vals)
        if {"state", "file"} & set(vals):
            self.hiring_id._his_check_complete()
        return res


class HisHrDocumentRejectWizard(models.TransientModel):
    _name = "his.hr.document.reject.wizard"
    _description = "Reject an HR Document"

    document_id = fields.Many2one("his.hr.document", required=True, ondelete="cascade")
    reason = fields.Char(required=True, help="Sent to the person, with the link to send it again.")

    def action_reject(self):
        self.ensure_one()
        doc = self.document_id
        doc.action_reject(self.reason)
        hiring = doc.sudo().hiring_id
        if hiring and hiring.state in ("collecting", "checking") and not doc.employee_id:
            hiring._his_reopen()
            self.env.ref("his_hr_lifecycle.mail_template_hiring_rejected").sudo().with_context(
                lang=his_lang(self.env)
            ).send_mail(doc.id, email_values=his_detached_mail(hiring.company_id._his_hr_user("admin")))
        return {"type": "ir.actions.act_window_close"}
