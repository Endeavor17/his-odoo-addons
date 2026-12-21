import logging

import psycopg2
from odoo import models
from odoo.exceptions import AccessError, ConcurrencyError, RedirectWarning, UserError

from ..letterhead import swap_letterhead

_logger = logging.getLogger(__name__)


class Py3oReport(models.TransientModel):
    _inherit = "py3o.report"

    def _create_single_report(self, model_instance, data):
        # Un champ de modele faux (py3o.objects.champ_inconnu) leve une erreur Genshi
        # brute : on la traduit en message qui nomme le document a corriger.
        try:
            return super()._create_single_report(model_instance, data)
        except (UserError, AccessError, RedirectWarning, ConcurrencyError, MemoryError, psycopg2.Error):
            # Erreurs metier, rejouables (ConcurrencyError, base) ou systeme : telles quelles.
            raise
        except Exception as exc:  # pylint: disable=broad-exception-caught
            _logger.info("Template of %s could not be filled", self.ir_actions_report_id.name, exc_info=True)
            raise UserError(
                self.env._(
                    'The template of the document "%(report)s" could not be filled: %(error)s',
                    report=self.ir_actions_report_id.name,
                    error=exc,
                )
            ) from exc

    def _convert_single_report(self, result_path, model_instance, data):
        # Filled .odt, before LibreOffice: the record's company letterhead replaces the template's.
        report = self.ir_actions_report_id
        if report.his_company_letterhead and model_instance:
            images = report._his_letterhead(model_instance[:1])
            if images:
                with open(result_path, "rb") as f:
                    odt = f.read()
                with open(result_path, "wb") as f:
                    f.write(swap_letterhead(odt, images))
        return super()._convert_single_report(result_path, model_instance, data)
