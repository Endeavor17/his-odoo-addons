from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .titles import his_title


class HisHrDocument(models.Model):
    _name = "his.hr.document"
    _description = "HR Document"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "employee_id, type_id"

    # Sans salarie tant que la recrue n'a pas signe (his_hr_lifecycle porte le
    # second rattachement, a l'embauche, et la contrainte « l'un des deux »).
    employee_id = fields.Many2one("hr.employee", ondelete="cascade", index=True)
    type_id = fields.Many2one("his.hr.document.type", string="Type", required=True, ondelete="restrict")
    file = fields.Binary(attachment=True)
    file_name = fields.Char()
    state = fields.Selection(
        [("missing", "Missing"), ("uploaded", "Uploaded"), ("rejected", "Rejected"), ("accepted", "Accepted")],
        default="missing",
        required=True,
        tracking=True,
    )
    reject_reason = fields.Char()
    checked_by_id = fields.Many2one("res.users", string="Checked By", readonly=True)
    checked_on = fields.Date(readonly=True)
    confidentiality = fields.Selection(related="type_id.confidentiality", store=True)
    medical = fields.Boolean(related="type_id.medical", store=True)
    # precompute : la valeur doit etre la a l'INSERT, l'index partiel la lit.
    multiple = fields.Boolean(related="type_id.multiple", store=True, precompute=True)
    retention_until = fields.Date(compute="_compute_retention_until", store=True)
    retention_flagged = fields.Boolean(readonly=True, copy=False)

    # Unique par type, sauf les pieces repetees (vague 2) : index partiel.
    _employee_type_uniq = models.UniqueIndex(
        "(employee_id, type_id) WHERE multiple IS NOT TRUE", "This employee already has a document of this type."
    )

    def _his_check_accept(self, states):
        if "accepted" in states and not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration accepts a document."))

    @api.model_create_multi
    def create(self, vals_list):
        docs = super().create(vals_list)
        docs._his_check_accept(set(docs.mapped("state")))
        return docs

    def write(self, vals):
        self._his_check_accept({vals.get("state")})
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            if {"checked_by_id", "checked_on"} & vals.keys() and "state" not in vals:
                raise AccessError(_("A document is checked through its buttons only."))
            if "file" in vals and "state" not in vals and self.filtered(lambda d: d.state == "accepted"):
                vals = dict(vals, state="uploaded")  # un nouveau fichier se controle a nouveau
        return super().write(vals)

    @api.depends("type_id", "employee_id", "file_name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(
                rec, rec.sudo().type_id.name or self.env._("HR Document"), rec.employee_id or rec.file_name
            )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_filed(self):
        # Conservation signalee, jamais supprimee : seule une piece attendue et
        # jamais deposee peut partir (les chemins systeme passent en sudo).
        if not self.env.su and self.filtered(lambda d: d.state != "missing" or d.file_name):
            raise UserError(_("A filed HR document is never deleted: its retention end is flagged instead."))

    @api.depends("checked_on", "create_date", "type_id.retention_months")
    def _compute_retention_until(self):
        for doc in self:
            months = doc.type_id.retention_months
            base = doc.checked_on or (doc.create_date and doc.create_date.date())
            doc.retention_until = base + relativedelta(months=months) if months and base else False

    @api.onchange("file")
    def _onchange_file(self):
        if self.file and self.state in ("missing", "rejected"):
            self.state = "uploaded"

    def action_accept(self):
        # Le controle de fond est celui de l'Administration RH (p.2 Δ5).
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration accepts a document."))
        self.write(
            {
                "state": "accepted",
                "reject_reason": False,
                "checked_by_id": self.env.uid,
                "checked_on": fields.Date.today(),
            }
        )

    def action_reject(self, reason=None):
        if not (reason or "").strip():
            raise UserError(_("Give the reason of the rejection: it is sent back to the person."))
        self.write(
            {
                "state": "rejected",
                "reject_reason": reason.strip(),
                "checked_by_id": self.env.uid,
                "checked_on": fields.Date.today(),
            }
        )

    @api.model
    def _cron_retention_review(self):
        """Signale, sans jamais supprimer : un humain archive ou detruit."""
        echus = self.search([("retention_until", "<", fields.Date.today()), ("retention_flagged", "=", False)])
        for doc in echus:
            user = (doc.employee_id.company_id or self.env.company)._his_hr_user("admin")
            doc.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=user._his_lang_env()._("Retention period over: archive or destroy"),
                user_id=user.id,
            )
        echus.retention_flagged = True
