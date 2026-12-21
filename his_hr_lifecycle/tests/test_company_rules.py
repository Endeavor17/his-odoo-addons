# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Une societe ne lit pas les dossiers RH d'une autre."""

from odoo.tests import tagged

from .common import HisHiringCase

# Le dossier RH des modules HIS : chaque modele a sa regle de societe, quand son module est installe.
COMPANY_RULED = (
    "his.acad.contract",
    "his.acad.sheet",
    "his.acad.sheet.line",
    "his.hr.hiring",
    "his.hr.job.request",
    "his.hr.salary.grid",
    "his.hr.departure",
    "his.hr.deadline",
    "his.hr.contract.review",
    "his.hr.cnas.reduction",
    "his.hr.medical.visit",
    "his.hr.asset.line",
    "his.hr.acknowledgement",
    "his.hr.document",
    "his.hr.time.anomaly",
    "his.hr.overtime.request",
    "his.hr.shift.change",
    "his.hr.time.alert",
    "his.hr.punch",
    "his.hr.mobility.request",
    "his.hr.qvp.campaign",
    "his.hr.retention.case",
    "his.hr.turnover.report",
    "his.hr.training.need",
    "his.hr.training.plan",
    "his.hr.qvp.answer",
    "his.hr.qvp.rating",
    "his.hr.qvp.team.result",
    "his.hr.pay.issue",
    "his.purchase.anomaly",
    "his.cash.count",
    "his.hr.development.action",
    "his.hr.training.plan.line",
    "his.hr.qvp.team.line",
    "his.hr.retention.signal",
    "his.hr.retention.solution",
    "his.hr.turnover.line",
    "his.hr.turnover.cost",
    "his.hr.turnover.action",
    "his.hr.mobility.suggestion",
    "his.hr.mobility.opinion",
    "his.acad.renewal",
    "his.hr.departure.line",
    "his.hr.followup",
    "his.hr.job.request.opinion",
    "his.inventaire.annuel",
    "his.hr.mission",
    "his.hr.work.attestation",
)


@tagged("post_install", "-at_install")
class TestCompanyRules(HisHiringCase):
    def test_every_hr_file_has_a_company_rule(self):
        Rule = self.env["ir.rule"].sudo()
        for model in COMPANY_RULED:
            if model not in self.env:
                continue
            rules = Rule.search([("model_id.model", "=", model), ("global", "=", True)])
            self.assertTrue(
                any("company_ids" in (rule.domain_force or "") for rule in rules), "%s has no company rule" % model
            )

    def test_another_company_reads_no_hiring_document_or_departure(self):
        hiring = self._hiring()
        other = self.env["res.company"].create({"name": "Autre etablissement"})
        groups = [self.env.ref(x).id for x in ("base.group_user", "hr.group_hr_user", "his_hr_dossier.group_hr_admin")]
        foreign = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "RH Autre",
                    "login": "zz_rh_autre",
                    "company_id": other.id,
                    "company_ids": [(6, 0, other.ids)],
                    "group_ids": [(6, 0, groups)],
                }
            )
        )
        departure = self.env["his.hr.departure"].create(
            {
                "employee_id": self.employee.id,
                "reason": "resignation",
                "resignation_received_on": self.today,
                "effective_date": self.today,
            }
        )
        for records in (hiring, hiring.sudo().document_ids, departure):
            self.assertTrue(records)
            self.assertFalse(
                self.env[records._name].with_user(foreign).search([("id", "in", records.ids)]), records._name
            )
            self.assertEqual(
                self.env[records._name].with_user(self.admin_user).search([("id", "in", records.ids)]), records
            )
