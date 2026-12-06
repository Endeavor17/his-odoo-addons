"""Refonte RH etape 2, direction A « Registre » : la demande de conge dit le
solde apres la demande, la duree en clair, qui decide et ce qui se passe ensuite."""

from datetime import date

from .common import HisLeaveCase


class TestRegistre(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.annual = ref("his_hr_leave.leave_type_annual")
        cls.unpaid = ref("his_hr_leave.leave_type_unpaid")
        cls.sick = ref("his_hr_leave.leave_type_sick")
        cls.env["hr.leave.allocation"].create(
            {
                "employee_id": cls.employee.id,
                "holiday_status_id": cls.annual.id,
                "number_of_days": 30,
                "date_from": date(2027, 1, 1),
                "date_to": date(2027, 12, 31),
            }
        ).action_approve()

    def _vals(self, leave_type, start, end, **kw):
        return {
            "employee_id": self.employee.id,
            "holiday_status_id": leave_type.id,
            "request_date_from": start,
            "request_date_to": end,
            **kw,
        }

    def _leave(self, leave_type, start, end, **kw):
        return self.env["hr.leave"].with_user(self.employee_user).create(self._vals(leave_type, start, end, **kw))

    def test_solde_apres_la_demande(self):
        Leave = self.env["hr.leave"].with_user(self.employee_user).with_context(default_request_date_from="2027-04-04")
        # Pas encore enregistree : le solde virtuel ne la compte pas encore.
        draft = Leave.new(self._vals(self.annual, date(2027, 4, 4), date(2027, 4, 6)))
        self.assertEqual(draft.number_of_days, 3)
        self.assertEqual(draft.his_balance_after, 27)
        # Enregistree : deja deduite, le solde apres ne la retire pas deux fois.
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 6))
        leave.invalidate_recordset()
        self.assertEqual(leave.with_context(default_request_date_from="2027-04-04").his_balance_after, 27)

    def test_duree_en_clair(self):
        one = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 4))
        three = self._leave(self.annual, date(2027, 4, 11), date(2027, 4, 13))
        half = self._leave(
            self.unpaid,
            date(2027, 4, 18),
            date(2027, 4, 18),
            request_date_from_period="am",
            request_date_to_period="am",
        )
        self.assertEqual(one.his_duration_label, "1 day")
        self.assertEqual(three.his_duration_label, "3 days")
        self.assertEqual(half.his_duration_label, "Half a day")

    def test_qui_decide_et_la_suite(self):
        annual = self._leave(self.annual, date(2027, 5, 2), date(2027, 5, 3))
        text = annual.with_user(self.employee_user).his_next_step
        self.assertIn("Decision by %s." % self.manager_user.name, text)
        self.assertIn("48 hours", text)
        self.assertIn("You are notified of the decision.", text)
        # L'approbateur lui-meme lit qu'il decide.
        self.assertEqual(annual.with_user(self.manager_user).his_next_step, "You decide on this request.")
        # Un tiers (la RH) ne lit pas « vous etes prevenu ».
        self.assertNotIn("notified", annual.with_user(self.talent_user).his_next_step)

        sick = self._leave(self.sick, date(2027, 5, 9), date(2027, 5, 10))
        self.assertIn("Decision by %s." % self.admin_user.name, sick.with_user(self.employee_user).his_next_step)
        unpaid = self._leave(self.unpaid, date(2027, 5, 16), date(2027, 5, 17))
        self.assertIn(
            "Approval by %s, then validation by HR." % self.manager_user.name,
            unpaid.with_user(self.employee_user).his_next_step,
        )
        # Deuxieme etape : la RH decide.
        unpaid.with_user(self.manager_user).action_approve()
        self.assertEqual(unpaid.state, "validate1")
        unpaid.invalidate_recordset()
        self.assertIn("Decision by %s." % self.admin_user.name, unpaid.with_user(self.employee_user).his_next_step)
        annual.with_user(self.manager_user).action_approve()
        self.assertFalse(annual.his_next_step)

    def test_motif_du_refus_sur_la_demande(self):
        leave = self._leave(self.annual, date(2027, 6, 6), date(2027, 6, 7))
        action = leave.with_user(self.manager_user).action_his_refuse()
        self.env["his.hr.leave.refuse.wizard"].with_user(self.manager_user).with_context(action["context"]).create(
            {"reason": "Exam period"}
        ).action_refuse()
        self.assertEqual(leave.state, "refuse")
        self.assertEqual(leave.with_user(self.employee_user).his_refuse_reason, "Exam period")
        # Un refus interne sans motif ne garde pas l'ancien.
        leave.sudo().write({"state": "confirm"})
        leave.sudo().action_refuse()
        self.assertFalse(leave.his_refuse_reason)

    def test_vues(self):
        arch = self.env["hr.leave"].with_user(self.employee_user).get_views([(False, "form")])["views"]["form"]["arch"]
        for needle in ("o_his_registre", 'special="save"', "his_next_step", "his_balance_after", "his_duration_label"):
            self.assertIn(needle, arch)
        # La liste d'approbation a sa carte ; « Mes conges » garde celle du coeur.
        approve = self.env.ref("hr_holidays.hr_leave_action_action_approve_department")
        self.assertEqual(
            approve.view_ids.filtered(lambda v: v.view_mode == "kanban").view_id,
            self.env.ref("his_hr_leave.hr_leave_view_kanban_his_registre"),
        )
        mine = self.env.ref("hr_holidays.hr_leave_view_kanban_my")
        my_arch = self.env["hr.leave"].with_user(self.employee_user).get_view(mine.id, "kanban")["arch"]
        self.assertIn("date_part", my_arch)
        self.assertNotIn("o_his_leave_row", my_arch)
