import base64
from urllib.parse import quote

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError

DESIGNER = "his_report_templates.group_template_designer"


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

    def action_his_reset_template(self):
        self._his_check_designer()
        for report in self.sudo():
            report._his_set_template(False)

    def _his_set_template(self, template):
        """Point the report at `template` (sudo) and drop the previous one if orphan."""
        old = self.py3o_template_id
        self.py3o_template_id = template
        if old and not self.search_count([("py3o_template_id", "=", old.id)]):
            old.unlink()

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
    def _his_render_py3o_as(self, report_ref, res_ids, filetype):
        """The same report and template in another format (a Word copy of a PDF document):
        an in-memory variant of the report, so OCA and the stored report stay untouched."""
        self._his_check_print(report_ref, res_ids)
        report = self._get_report(report_ref)
        # No attachment reuse: the stored file of the main format must never be read or replaced.
        variant = report.new({"py3o_filetype": filetype, "attachment": False, "attachment_use": False}, origin=report)
        content, _filetype = self.env["py3o.report"].new({"ir_actions_report_id": variant}).create_report(res_ids, None)
        return content
