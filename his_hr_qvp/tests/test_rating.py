from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestRating(HisQvpCase):
    def _rating(self, campaign, employee):
        return self.env["his.hr.qvp.rating"].search(
            [("campaign_id", "=", campaign.id), ("employee_id", "=", employee.id)]
        )

    def test_ratings_created_with_manager_task(self):
        campaign = self._campaign(self.employee | self.receiving_emp)
        rating = self._rating(campaign, self.employee)
        self.assertEqual(rating.manager_id, self.manager_user)
        self.assertFalse(self._rating(campaign, self.receiving_emp), "no manager, no rating")
        task = campaign.activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertEqual((len(task), task.date_deadline), (1, date(2027, 3, 31)))

    def test_example_required_with_score(self):
        rating = self._rating(self._campaign(self.employee), self.employee).with_user(self.manager_user)
        with self.assertRaises(ValidationError):
            rating.write({"score": "4"})
        rating.write({"score": "4", "example": "Ran the enrolment week alone."})
        self.assertEqual(rating.score, "4")

    def test_rating_access_and_lock(self):
        campaign = self._campaign(self.employee)
        rating = self._rating(campaign, self.employee)
        with self.assertRaises(AccessError):
            rating.with_user(self.employee_user).read(["score"])
        self.assertFalse(self.env["his.hr.qvp.rating"].with_user(self.receiving_user).search([]))
        with self.assertRaises(AccessError):
            rating.with_user(self.manager_user).write({"employee_id": self.teacher.id})
        rating.with_user(self.manager_user).write({"score": "2", "example": "Late twice on reports."})
        campaign._his_close()
        with self.assertRaises(UserError):
            rating.with_user(self.manager_user).write({"score": "3"})
        self.env.invalidate_all()
        self.assertEqual(rating.with_user(self.talent_user).read(["score"])[0]["score"], "2")

    def test_talent_view_figures(self):
        jan = self._campaign(self.employee, month=date(2027, 1, 1))
        self._rating(jan, self.employee).with_user(self.manager_user).write({"score": "4", "example": "Good."})
        self._reply(self._answer_of(jan, self.employee), value=5)
        march = self._campaign(self.employee)
        self._rating(march, self.employee).with_user(self.manager_user).write({"score": "2", "example": "Absent."})
        self._reply(self._answer_of(march, self.employee), value=1)
        Anomaly = self.env["his.hr.time.anomaly"]
        for day in (1, 2, 3):
            Anomaly.create(
                {
                    "employee_id": self.employee.id,
                    "work_date": date(2027, 3, day),
                    "kind": "late",
                    "state": "unjustified",
                }
            )
        self.env["his.hr.development.action"].create(
            {"employee_id": self.employee.id, "kind": "other", "name": "Talk", "owner_id": self.talent_user.id}
        )
        emp = self.employee.with_user(self.talent_user)
        self.assertEqual(
            (
                emp.his_qvp_colour,
                emp.his_satisfaction_last,
                emp.his_satisfaction_avg,
                emp.his_anomalies_3m,
                emp.his_open_actions,
            ),
            ("red", 2, 3.0, 3, 1),
        )

    def test_talent_view_fields_hidden(self):
        for user in (self.manager_user, self.employee_user, self.director_user):
            with self.assertRaises(AccessError):
                self.employee.with_user(user).read(["his_qvp_colour"])
