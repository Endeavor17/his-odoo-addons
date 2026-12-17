# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models
from odoo.exceptions import AccessError


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _get_rendering_context(self, report, docids, data):
        # La route /report/<format>/<rapport>/<ids> du coeur ignore les groupes du rapport (ils
        # ne cachent que le menu Imprimer), et nos gabarits lisent souvent en sudo : un rapport
        # HIS n'est imprime que par ses groupes, sur des fiches lisibles. Les traitements qui
        # impriment pour quelqu'un passent en sudo. Les rapports py3o ont leur propre controle
        # (his_report_templates), a l'entree de leur rendu.
        if not self.env.su and report.report_type.startswith("qweb") and report.report_name.startswith("his_"):
            if report.group_ids and not report.group_ids & self.env.user.all_group_ids:
                raise AccessError(self.env._("You are not allowed to print the document %s.", report.name))
            if docids:
                self.env[report.model].browse(docids).check_access("read")
        return super()._get_rendering_context(report, docids, data)
