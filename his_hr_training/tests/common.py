"""Le monde des tests formation : celui des conges (vague 2), fige au mardi
9 mars 2027, plus une ecole agreee, HTC, un formateur, un theme et une salle."""

import base64
from datetime import datetime

from odoo.addons.his_hr_leave.tests.common import HisLeaveCase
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
