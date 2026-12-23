"""Un responsable des evenements sans role RH : ses evenements s'ouvrent, sans les onglets de la Formation."""

from datetime import timedelta

from odoo import fields
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestEventOnlyUser(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, "zz_events_only", groups="base.group_user,event.group_event_manager")
        cls.hr = new_test_user(cls.env, "zz_events_hr", groups="base.group_user,his_hr_dossier.group_hr_training")
        now = fields.Datetime.now()
        cls.vals = {"date_begin": now + timedelta(days=5), "date_end": now + timedelta(days=5, hours=3)}
        cls.training = cls.env["event.event"].create(
            {
                "name": "Session",
                "event_type_id": cls.env.ref("his_hr_training.event_type_training").id,
                **cls.vals,
            }
        )
        cls.view = cls.env.ref("event.view_event_form")

    def test_opens_and_edits_any_event(self):
        Event = self.env["event.event"].with_user(self.user)
        form = Form(Event, self.view)
        form.name = "Open day"
        form.date_begin, form.date_end = self.vals["date_begin"], self.vals["date_end"]
        event = form.save()
        for record in (event, Event.browse(self.training.id)):
            with Form(record, self.view) as form:
                form.name = "Renamed"
            self.assertEqual(record.name, "Renamed")

    def test_registration_opens(self):
        registration = self.env["event.registration"].create({"event_id": self.training.id, "name": "Guest"})
        with Form(registration.with_user(self.user)) as form:
            form.name = "Guest 2"
        self.assertEqual(registration.name, "Guest 2")

    def test_training_tabs_stay_with_hr(self):
        Event = self.env["event.event"]
        tab = 'name="his_training_file"'
        self.assertNotIn(tab, Event.with_user(self.user).get_view(self.view.id, "form")["arch"])
        self.assertIn(tab, Event.with_user(self.hr).get_view(self.view.id, "form")["arch"])
