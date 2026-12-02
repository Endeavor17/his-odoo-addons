"""Le monde des tests formation : celui des conges (vague 2), fige au mardi
9 mars 2027, plus une ecole agreee, HTC, un formateur, un theme et une salle."""

import base64
from datetime import datetime

from odoo.addons.his_hr_leave.tests.common import HisLeaveCase
from odoo.tests import new_test_user
from odoo.tests.common import freeze_time

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PDF64 = base64.b64encode(PDF)


class HisTrainingCase(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(freeze_time("2027-03-09 10:00:00"))
        cls.employee_user.group_ids = [(4, cls.env.ref("his_hr_leave.group_hr_employee").id)]
        Partner = cls.env["res.partner"]
        cls.school = Partner.create(
            {
                "name": "Ecole Agreee (test)",
                "is_company": True,
                "vat": "000016001234567",
                "his_rc": "16/00-1234567B21",
                "email": "ecole@school.test",
                "his_training_provider": "school",
            }
        )
        cls.env["his.supplier.document"].create(
            {
                "partner_id": cls.school.id,
                "doc_type": "training_approval",
                "name": "AGR-2027-01",
                "received_on": "2027-01-10",
                "expires_on": "2027-12-31",
            }
        )
        cls.htc = Partner.create(
            {
                "name": "HTC (test)",
                "is_company": True,
                "vat": "000016007654321",
                "his_rc": "16/00-7654321B21",
                "email": "htc@htc.test",
                "his_training_provider": "htc",
            }
        )
        # Le dossier fournisseur (Finance) est hors sujet ici : valide, sans pieces exigees.
        (cls.school | cls.htc).write({"his_documents_exempt": True, "his_supplier_status": "validated"})
        cls.env.company.his_finance_confirms = True
        cls.finance_user = new_test_user(
            cls.env,
            login="finance.training@his.test",
            name="Fatima Finance",
            groups="base.group_user,his_purchase_finance.group_finance",
            email="finance.training@his.test",
        )
        cls.purchase_manager = new_test_user(
            cls.env,
            login="pm.training@his.test",
            name="Paul Achats",
            groups="base.group_user,purchase.group_purchase_manager",
        )
        cls.theme = cls.env["his.hr.training.theme"].create({"name": "Excel avance"})
        cls.trainer = Partner.create(
            {
                "name": "Formateur Test",
                "parent_id": cls.school.id,
                "email": "formateur@school.test",
                "his_is_trainer": True,
                "his_trainer_theme_ids": [(6, 0, cls.theme.ids)],
                "his_trainer_cv": PDF64,
                "his_trainer_cv_name": "cv.pdf",
            }
        )
        cls.room = cls.env["his.hr.training.room"].create({"name": "Salle A (test)", "site": "HIS", "capacity": 10})
        cls.training_type = cls.env.ref("his_hr_training.event_type_training")
        cls.induction_type = cls.env.ref("his_hr_lifecycle.event_type_induction")

    def _session(self, **kw):
        vals = {
            "name": "Excel avance - mars",
            "event_type_id": self.training_type.id,
            "date_begin": datetime(2027, 3, 23, 8, 0),
            "date_end": datetime(2027, 3, 23, 16, 0),
            "his_theme_id": self.theme.id,
            "his_provider_kind": "school",
            "his_provider_id": self.school.id,
            "his_trainer_id": self.trainer.id,
            "his_room_id": self.room.id,
            "his_cost": 50000,
        }
        vals.update(kw)
        return self.env["event.event"].create(vals)

    def _doc(self, session, kind):
        return self.env["his.hr.training.document"].create(
            {"event_id": session.id, "kind": kind, "file": PDF64, "file_name": "%s.pdf" % kind}
        )

    def _approved_plan(self, budget=200000, cost=60000):
        plan = self.env["his.hr.training.plan"].search([("year", "=", 2027)])
        if plan:
            return plan
        plan = self.env["his.hr.training.plan"].create(
            {
                "year": 2027,
                "budget": budget,
                "line_ids": [(0, 0, {"name": "Excel", "theme_id": self.theme.id, "estimated_cost": cost})],
            }
        )
        plan.action_submit()
        plan.with_user(self.head_user).action_approve()
        plan.with_user(self.director_user).action_approve()
        return plan

    def _ready(self, **kw):
        """Session du plan, pieces completes, verifiee : prete."""
        plan = self._approved_plan()
        session = self._session(his_plan_line_id=plan.line_ids.id, **kw)
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        session.with_user(self.training_user).action_his_check()
        return session

    def _register(self, session, employee):
        return self.env["event.registration"].create(
            {
                "event_id": session.id,
                "partner_id": (employee.user_id.partner_id or employee.work_contact_id).id,
                "his_employee_id": employee.id,
            }
        )

    def _order(self, session, criterion="quality", note="Approved school chosen in the plan."):
        wizard = (
            self.env["his.hr.training.order"]
            .with_user(self.training_user)
            .create({"event_id": session.id, "criterion": criterion, "note": note})
        )
        wizard.action_confirm()
        return session.his_order_id

    def _confirm_order(self, order):
        """Confirmee par la Finance, puis approuvee si la validation en deux temps l'exige."""
        order.with_user(self.finance_user).button_confirm()
        if order.state == "to approve":
            order.with_user(self.purchase_manager).button_approve()
        return order
