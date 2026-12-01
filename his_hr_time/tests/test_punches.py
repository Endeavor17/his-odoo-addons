import base64
from datetime import date

from odoo.exceptions import AccessError
from odoo.tests.common import freeze_time

from .common import MONDAY, HisTimeCase, utc


class TestPunches(HisTimeCase):
    def test_import_matches_employee_and_dedups(self):
        result = self.Punch.his_import_rows(
            [*self._rows("2027-03-08 07:55:00", "2027-03-08 07:55:00", "2027-03-08 17:05:00"), {"personnel_id": "1001"}]
        )
        self.assertEqual(result, {"created": 2, "duplicates": 1, "unmatched": 0, "invalid": 1})
        punches = self.Punch.search([("personnel_id", "=", "1001")])
        self.assertEqual(punches.employee_id, self.employee)
        self.assertEqual(min(punches.mapped("timestamp")), utc(2027, 3, 8, 7, 55))

    def test_unmatched_personnel_id_kept(self):
        result = self.Punch.his_import_rows(self._rows("2027-03-08 08:00:00", pid="9999"))
        self.assertEqual(result["unmatched"], 1)
        punch = self.Punch.search([("personnel_id", "=", "9999")])
        self.assertFalse(punch.employee_id)

    def test_late_personnel_id_links_waiting_punches(self):
        other = self.env["hr.employee"].create({"name": "New Badge", "tz": "Africa/Algiers"})
        self._punch("2027-03-08 08:00:00", "2027-03-08 17:00:00", pid="3003")
        other.his_zk_personnel_id = "3003"
        self.assertEqual(self.Punch.search([("personnel_id", "=", "3003")]).employee_id, other)
        self.assertEqual(self.env["hr.attendance"].search_count([("employee_id", "=", other.id)]), 1)

    def test_feeder_can_only_create_punches(self):
        feeder = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Turnstile Feeder",
                    "login": "feeder@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_time.group_hr_time_feed").id])],
                }
            )
        )
        result = self.Punch.with_user(feeder).his_import_rows(self._rows("2027-03-08 08:00:00"))
        self.assertEqual(result["created"], 1)
        punch = self.Punch.search([("personnel_id", "=", "1001")])
        with self.assertRaises(AccessError):
            punch.with_user(feeder).write({"device": "X"})
        with self.assertRaises(AccessError):
            punch.with_user(feeder).unlink()
        with self.assertRaises(AccessError):
            self.env["his.hr.time.anomaly"].with_user(feeder).search([])
        with self.assertRaises(AccessError):
            self.Punch.with_user(self.employee_user).his_import_rows(self._rows("2027-03-08 09:00:00"))

    def test_work_date_uses_day_start_hour(self):
        self.calendar.his_day_start_hour = 12
        self.Punch.his_import_rows(self._rows("2027-03-09 05:30:00"))
        punch = self.Punch.search([("personnel_id", "=", "1001")])
        self.assertEqual(punch.work_date, date(2027, 3, 8))
        self.calendar.his_day_start_hour = 0
        punch._compute_work_date()
        self.assertEqual(punch.work_date, date(2027, 3, 9))

    def _attendances(self, employee=None):
        return self.env["hr.attendance"].search([("employee_id", "=", (employee or self.employee).id)])

    def test_first_and_last_punch_make_the_attendance(self):
        self._punch("2027-03-08 07:55:00", "2027-03-08 12:01:00", "2027-03-08 13:02:00", "2027-03-08 17:05:00")
        att = self._attendances()
        self.assertEqual(len(att), 1)
        self.assertTrue(att.his_from_punches)
        self.assertEqual((att.check_in, att.check_out), (utc(2027, 3, 8, 7, 55), utc(2027, 3, 8, 17, 5)))
        # Un pointage tardif du meme jour etend la presence, sans la dupliquer.
        self._punch("2027-03-08 18:30:00")
        self.assertEqual(self._attendances(), att)
        self.assertEqual(att.check_out, utc(2027, 3, 8, 18, 30))

    def test_single_punch_makes_no_attendance(self):
        self._punch("2027-03-08 07:55:00")
        self.assertFalse(self._attendances())

    def test_night_shift_is_one_work_day(self):
        night = self._calendar("Night", (0, 20, 24), (1, 0, 6), day_start=12)
        self.employee.resource_calendar_id = night
        # A 10 h, la nuit de lundi (jusqu'a mardi midi) n'est pas finie : pas de controle.
        self._punch("2027-03-08 19:58:00")
        self.assertFalse(self._anomalies(self.employee))
        self._punch("2027-03-09 06:03:00")
        att = self._attendances()
        self.assertEqual(len(att), 1)
        self.assertEqual(att.his_work_date, MONDAY)
        with freeze_time("2027-03-09 13:00:00"):
            self.Anomaly._his_match_day(MONDAY)
        self.assertFalse(self._anomalies(self.employee))

    def test_officer_correction_is_kept(self):
        self._punch("2027-03-08 07:55:00", "2027-03-08 17:05:00")
        att = self._attendances()
        att.with_user(self.attendance_user).check_out = utc(2027, 3, 8, 17, 30)
        self.assertFalse(att.his_from_punches)
        self._punch("2027-03-08 18:00:00")
        self.assertEqual(self._attendances(), att)
        self.assertEqual(att.check_out, utc(2027, 3, 8, 17, 30))

    def test_reimport_is_idempotent(self):
        rows = self._rows("2027-03-08 07:55:00", "2027-03-08 17:05:00")
        self.Punch.his_import_rows(rows)
        att = self._attendances()
        result = self.Punch.his_import_rows(rows)
        self.assertEqual(result["created"], 0)
        self.assertEqual(result["duplicates"], 2)
        self.assertEqual(self.Punch.search_count([("personnel_id", "=", "1001")]), 2)
        self.assertEqual(self._attendances(), att)

    def test_hr_typed_attendance_untouched(self):
        typed = self.env["hr.attendance"].create(
            {"employee_id": self.employee.id, "check_in": utc(2027, 3, 8, 8), "check_out": utc(2027, 3, 8, 17)}
        )
        self._punch("2027-03-08 07:55:00", "2027-03-08 17:05:00")
        self.assertEqual(self._attendances(), typed)
        self.assertEqual((typed.check_in, typed.check_out), (utc(2027, 3, 8, 8), utc(2027, 3, 8, 17)))

    def test_file_import_csv(self):
        content = "Badge;Time;Terminal\n1001;08/03/2027 07:55;T1\n1001;08/03/2027 17:05;T1\n1002;garbage;T1\n"
        wizard = (
            self.env["his.hr.punch.import"]
            .with_user(self.attendance_user)
            .create(
                {
                    "file": base64.b64encode(content.encode()),
                    "filename": "export.csv",
                    "columns": "Badge,Time,Terminal",
                }
            )
        )
        wizard.action_import()
        self.assertIn("2 punch(es) imported", wizard.result)
        self.assertIn("1 unreadable", wizard.result)
        self.assertEqual(len(self._attendances()), 1)
        self.assertEqual(
            self.env["ir.config_parameter"].sudo().get_param("his_hr.punch_columns"), "Badge,Time,Terminal"
        )
