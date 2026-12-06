"""Audit UX RH (2026-12-03), bug 3 : le questionnaire QVP s'ouvre dans
la langue de l'invite."""

from odoo.addons.his_hr_dossier.tests.common import his_french
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestLangue(HisQvpCase):
    def test_questionnaire_dans_la_langue_de_l_invite(self):
        his_french(self, "his_hr_qvp")
        self.env["res.lang"]._activate_lang("ar_001")
        self.employee_user.lang = "fr_FR"
        campaign = self._campaign(self.employee)
        inp = self._answer_of(campaign, self.employee).sudo().user_input_id
        self.assertEqual(inp.lang_id.code, "fr_FR")
