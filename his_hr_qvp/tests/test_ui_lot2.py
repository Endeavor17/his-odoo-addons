"""Audit UX RH (2026-12-03), lot 2 : titres lisibles, annees sans separateur,
« pas de reponse » au lieu de zero, et le bouton du courriel QVP mene au
questionnaire."""

import lxml.html
from lxml import etree
from odoo.models import BaseModel
from odoo.tests import tagged

from .common import MARCH, HisQvpCase


@tagged("post_install", "-at_install")
class TestTitresEtFormats(HisQvpCase):
    def test_chaque_modele_rh_avec_fil_a_un_titre(self):
        """Sans titre, l'objet d'un courriel et le fil d'Ariane affichent
        « his.hr.document,7 » (bugs 7 et 16)."""
        untitled = []
        for name in self.env:
            if not name.startswith("his.hr."):
                continue
            model = self.env[name]
            if model._abstract or model._transient or "message_ids" not in model._fields:
                continue
            own = type(model)._compute_display_name is not BaseModel._compute_display_name
            if not own and model._rec_name not in model._fields:
                untitled.append(name)
        self.assertEqual(untitled, [])

    def test_titre_d_une_piece_et_d_une_demande(self):
        doc_type = self.env.ref("his_hr_pay.doc_type_payslip", raise_if_not_found=False) or self.env[
            "his.hr.document.type"
        ].create({"name": "Payslip", "stage": "contract", "multiple": True})
        doc = self.env["his.hr.document"].create(
            {"employee_id": self.employee.id, "type_id": doc_type.id, "state": "accepted"}
        )
        self.assertIn(doc_type.name, doc.display_name)
        self.assertIn(self.employee.name, doc.display_name)
        overtime = self.env["his.hr.overtime.request"].create(
            {
                "employee_id": self.employee.id,
                "date": MARCH.replace(day=20),
                "reason_id": self.env.ref("his_hr_time.overtime_reason_exams").id,
                "hours": 2,
            }
        )
        self.assertIn(self.employee.name, overtime.display_name)
        self.assertNotIn("his.hr.", overtime.display_name)

    def test_les_annees_s_affichent_sans_separateur(self):
        """« 2 026 » : Odoo 19 lit l'option enable_formatting, pas format (bug 15)."""
        wrong = []
        for view in self.env["ir.ui.view"].search([("type", "in", ("list", "form")), ("model", "=like", "his.hr.%")]):
            model = self.env[view.model]
            for node in etree.fromstring(view.arch_db.encode()).iter("field"):
                name = node.get("name")
                if name != "year" or model._fields.get(name) is None or model._fields[name].type != "integer":
                    continue
                if "'enable_formatting': False" not in (node.get("options") or "").replace("false", "False"):
                    wrong.append(view.xml_id or view.name)
        self.assertEqual(wrong, [])


@tagged("post_install", "-at_install")
class TestPasDeReponse(HisQvpCase):
    def test_vue_talent_sans_note(self):
        """Une note va de 1 a 5 : zero veut dire « pas de note », la case reste vide."""
        arch = self.env.ref("his_hr_qvp.hr_employee_view_list_his_talent").arch_db
        for name in ("his_satisfaction_last", "his_satisfaction_avg"):
            node = etree.fromstring(arch.encode()).xpath("//field[@name='%s']" % name)[0]
            self.assertEqual(node.get("invisible"), "not %s" % name)

    def test_score_d_une_invitation_sans_reponse_cache(self):
        arch = (
            self.env["his.hr.qvp.campaign"]
            .with_user(self.talent_user)
            .get_views([(False, "form")])["views"]["form"]["arch"]
        )
        score = etree.fromstring(arch).xpath("//field[@name='answer_ids']//field[@name='score']")[0]
        self.assertEqual(score.get("invisible"), "state != 'done'")

    def test_turnover_signale_les_salaries_sans_date(self):
        co = self.env["res.company"].create({"name": "Undated (test)"})
        self.env["hr.employee"].create({"name": "No date", "company_id": co.id})
        report = self.env["his.hr.turnover.report"]._his_generate(co, 2027, 1)
        self.assertEqual(report.undated_count, 1)
        self.assertEqual(report.headcount_avg, 0)


@tagged("post_install", "-at_install")
class TestCourrielQvp(HisQvpCase):
    def test_le_bouton_du_courriel_ouvre_le_questionnaire(self):
        """Le gros bouton menait a la campagne, ecran reserve aux Talents (bug 6)."""
        campaign = self._campaign(self.employee)
        inp = self._answer_of(campaign, self.employee).sudo().user_input_id
        mail = (
            self.env["mail.mail"]
            .sudo()
            .search(
                [
                    ("model", "=", campaign._name),
                    ("res_id", "=", campaign.id),
                    ("recipient_ids", "in", self.employee_user.partner_id.ids),
                ]
            )
        )
        self.assertTrue(mail)
        body = mail.body_html
        # Le lien du texte ET le bouton : avant, seul le petit lien menait au questionnaire.
        hrefs = [a.get("href") or "" for a in lxml.html.fromstring(body).iter("a")]
        self.assertGreaterEqual(len([h for h in hrefs if h.endswith(inp.get_start_url())]), 2, hrefs)
        self.assertNotIn("model=his.hr.qvp.campaign", body)
