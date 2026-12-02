from datetime import date, datetime

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models.common import param
from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestSetup(HisTrainingCase):
    def test_training_type_flags_event(self):
        session = self._session()
        self.assertTrue(session.his_is_training)
        self.assertFalse(session.his_is_induction)
        self.assertTrue(session._his_records_history())

    def test_room_overlap_includes_induction(self):
        induction = self.env["event.event"].create(
            {
                "name": "Induction (test)",
                "event_type_id": self.induction_type.id,
                "date_begin": datetime(2027, 3, 23, 12, 0),
                "date_end": datetime(2027, 3, 23, 18, 0),
                "his_room_id": self.room.id,
            }
        )
        with self.assertRaises(ValidationError):
            self._session()
        induction.kanban_state = "cancel"
        self._session()
        # Meme salle, autre jour : libre.
        self._session(date_begin=datetime(2027, 3, 24, 8, 0), date_end=datetime(2027, 3, 24, 16, 0))

    def test_school_approval_validity(self):
        self.assertTrue(self.school._his_training_approval_valid(date(2027, 6, 1)))
        self.assertFalse(self.school._his_training_approval_valid(date(2028, 1, 5)))
        self.assertFalse(self.htc._his_training_approval_valid(date(2027, 6, 1)))
        self.env["his.supplier.document"].search(
            [("partner_id", "=", self.school.id), ("doc_type", "=", "training_approval")]
        ).non_compliant = True
        self.assertFalse(self.school._his_training_approval_valid(date(2027, 6, 1)))

    def test_settings_defaults(self):
        self.assertEqual(param(self.env, "training_confirm_hours", 0), 48)
        self.assertEqual(param(self.env, "training_exception_hours", 0), 72)
        self.assertEqual(param(self.env, "training_docs_htc", ""), "proforma,technical_sheet,trainer_cv")
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.his_hr_training_order_hours, 48)
