import base64
import hashlib
from urllib.parse import quote

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..wizards.his_template_upload import prepare_for_editor
from .his_template_draft import DESIGNER, URL_PARAM


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    his_template_source = fields.Selection(
        [("default", "Default file"), ("custom", "Uploaded")],
        string="Source",
        compute="_compute_his_template_source",
    )
    his_template_changed_by = fields.Many2one(related="py3o_template_id.write_uid", string="Changed by")
    his_template_changed_on = fields.Datetime(related="py3o_template_id.write_date", string="Changed on")
    his_template_file = fields.Binary(string="Template file", compute="_compute_his_template_file")
    his_template_previous_id = fields.Many2one("py3o.template", string="Previous template", readonly=True, copy=False)
    his_template_draft_by = fields.Many2one(
        "res.users", string="Draft by", compute="_compute_his_template_draft", compute_sudo=True
    )
    his_template_draft_on = fields.Datetime(
        string="Draft saved on", compute="_compute_his_template_draft", compute_sudo=True
    )
    his_template_editor = fields.Boolean(compute="_compute_his_template_editor")
    his_company_letterhead = fields.Boolean(
        string="Company Letterhead",
        help="At print, the letterhead pictures of the template (page styles lh_first and lh_next) are replaced "
        "by those of the printed record's company, when it has some.",
    )

    @api.depends("py3o_template_id")
    def _compute_his_template_source(self):
        for report in self:
            report.his_template_source = "custom" if report.py3o_template_id else "default"

    @api.depends("py3o_template_id", "py3o_template_fallback", "module")
    def _compute_his_template_file(self):
        for report in self:
            data = report.py3o_template_id.py3o_template_data
            if not data and report.report_type == "py3o":
                raw = (
                    self.env["py3o.report"]
                    .new({"ir_actions_report_id": report.id})
                    ._get_template_from_path(report.py3o_template_fallback)
                )
                data = raw and base64.b64encode(raw)
            report.his_template_file = data or False

    def _his_template_checksum(self):
        return hashlib.sha256(self.with_context(bin_size=False).his_template_file or b"").hexdigest()

    def _his_template_draft(self):
        return self.env["his.template.draft"].search([("report_id", "in", self.ids)])

    def _compute_his_template_draft(self):
        drafts = {draft.report_id.id: draft for draft in self._his_template_draft()}
        for report in self:
            draft = drafts.get(report.id)
            report.his_template_draft_by = draft and draft.write_uid
            report.his_template_draft_on = draft and draft.write_date

    def _compute_his_template_editor(self):
        self.his_template_editor = bool(self.env["ir.config_parameter"].sudo().get_param(URL_PARAM))

    def _his_check_designer(self):
        if not self.env.user.has_group(DESIGNER):
            raise AccessError(self.env._("Only a Template Designer can change a document template."))

    def action_his_download_template(self):
        self.ensure_one()
        filename = quote(f"{self.name}.odt")
        return {
            "type": "ir.actions.act_url",
            "target": "self",
            "url": f"/web/content/ir.actions.report/{self.id}/his_template_file?download=true&filename={filename}",
        }

    def action_his_edit_template(self):
        """Open the draft in the online editor; the first time, a copy of the template in use."""
        self.ensure_one()
        self._his_check_designer()
        Draft = self.env["his.template.draft"]
        Draft._his_editor_url()  # l'editeur ne repond pas : le dire ici, avant de quitter la liste
        draft = self._his_template_draft()
        if not draft:
            current = self.with_context(bin_size=False).his_template_file
            if not current:
                raise UserError(self.env._("This document has no template file to edit."))
            file = base64.b64encode(prepare_for_editor(base64.b64decode(current)))
            draft = Draft.sudo().create(
                {"report_id": self.id, "file": file, "source_checksum": self._his_template_checksum()}
            )
        return {
            "type": "ir.actions.client",
            "tag": "his_template_editor",
            "name": self.name,
            "params": {"draft_id": draft.id},
        }

    def action_his_apply_template(self):
        self.ensure_one()
        draft = self._his_template_draft()
        if not draft:
            raise UserError(self.env._("This document has no draft any more. Refresh the page."))
        return draft.action_apply()

    def action_his_reset_template(self):
        self._his_check_designer()
        for report in self.sudo().filtered("py3o_template_id"):
            report._his_set_template(self.env["py3o.template"], "reset")

    def action_his_restore_template(self):
        """Swap the template in use and the previous one: pressed twice, nothing changed."""
        self._his_check_designer()
        for report in self.sudo().filtered("his_template_previous_id"):
            previous = report.his_template_previous_id
            report._his_set_template(previous, "restore")
            previous.name = report.name  # « Changed by / on » nomme celui qui restaure

    def action_his_template_history(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Template changes: %s", self.name),
            "res_model": "his.template.log",
            "view_mode": "list",
            "domain": [("report_id", "=", self.id)],
            "target": "new",
        }

    def _his_set_template(self, template, action, note=False):
        """Put `template` in use (sudo; empty = the shipped file), keep the one it replaces as
        previous, drop the one before if orphan, and log who did it. Replacing the shipped file
        keeps the previous as it is: "Reset to default" already brings the shipped file back."""
        self.ensure_one()
        dropped = self.his_template_previous_id - template
        previous = (self.py3o_template_id or self.his_template_previous_id) - template
        self.write({"his_template_previous_id": previous.id, "py3o_template_id": template.id})
        if dropped and not self.search_count(
            ["|", ("py3o_template_id", "=", dropped.id), ("his_template_previous_id", "=", dropped.id)]
        ):
            dropped.unlink()
        self.env["his.template.log"].create({"report_id": self.id, "action": action, "note": note})

    def _his_letterhead(self, record):
        """{"lh_first": bytes, "lh_next": bytes} for the printed record, or {} to keep the template's own
        pictures. Hook: his_hr_documents gives the images of the record's company."""
        return {}

    @api.model
    def _render_py3o(self, report_ref, res_ids, data=None):
        self._his_check_print(report_ref, res_ids)
        return super()._render_py3o(report_ref, res_ids, data=data)

    @api.model
    def _his_check_print(self, report_ref, res_ids):
        # La route /report/py3o d'OCA appelle _render en sudo, et les expressions du
        # modele lisent alors en sudo : on verifie que l'utilisateur reel est dans les
        # groupes du rapport et lit les enregistrements imprimes. Un traitement qui
        # imprime pour le compte d'un utilisateur sans ces droits passe par SUPERUSER_ID.
        if self.env.uid != SUPERUSER_ID:
            report = self._get_report(report_ref)
            if report.group_ids and not report.group_ids & self.env.user.all_group_ids:
                raise AccessError(self.env._("You are not allowed to print the document %s.", report.name))
            if res_ids:
                self.env(su=False)[report.model].browse(res_ids).check_access("read")

    @api.model
    def _his_render_py3o_as(self, report_ref, res_ids, filetype, template_data=None):
        """The same report in another format (a Word copy of a PDF document) or from another
        template file (base64, the test of a draft): an in-memory variant of the report, so OCA
        and the stored report stay untouched."""
        self._his_check_print(report_ref, res_ids)
        report = self._get_report(report_ref)
        # No attachment reuse: the stored file of the main format must never be read or replaced.
        vals = {"py3o_filetype": filetype, "attachment": False, "attachment_use": False}
        if template_data:
            vals["py3o_template_id"] = self.env["py3o.template"].new({"py3o_template_data": template_data})
        variant = report.new(vals, origin=report)
        content, _filetype = self.env["py3o.report"].new({"ir_actions_report_id": variant}).create_report(res_ids, None)
        return content
