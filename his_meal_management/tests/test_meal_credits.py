from datetime import timedelta

import psycopg2
from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.his_access_base.tests.common import EveryRoleAtOnce
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from ..models.meal_subscription import ALLOWANCE_PARAM, LEDGER


def make_person(env, name, **vals):
    """A person, created where identity now lives.

    Fixtures create a `his.person` and hand back the partner underneath it,
    because that is what the wallet hangs off: the card mirrors onto
    `res.partner.barcode` and the POS sells to a partner. Every assertion about
    credits therefore reads the same as before this module gave up owning
    identity.

    No matricule is passed: his_person_core mints one, and it is the only thing
    allowed to. A test that invented one would be re-testing the socle's own
    suite, badly.

    sudo() because registering a person is a privileged act in this design and
    the meal groups deliberately hold no write access to the referential — the
    POS class below runs as a Meal Officer, who cannot create one. That is the
    rule under test in `test_a_card_cannot_be_issued_to_an_unregistered_contact`,
    not something to weaken here: this is fixture setup, and the officer's real
    workflow is to receive people from HR or the student import.
    """
    vals.setdefault("type_personne", "etudiant")
    vals.setdefault("source_system", "manual")
    return env["his.person"].sudo().create({"name": name, **vals})


def card_uid(n):
    """A 10-digit card UID reserved for tests.

    Same reasoning as `matricule`: the three real UIDs are live data in this
    database, so a fixture that writes one collides with it. The shape is kept
    honest — ten digits, leading zeros — so the tests still exercise the real
    format. Parsing tests use the genuine UIDs, because they write nothing.
    """
    return f"00009{n:05d}"


@tagged("post_install", "-at_install")
class TestMealCredits(TransactionCase):
    """The smallest set of checks that fails if the credit logic breaks."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.person = make_person(cls.env, "Ahmed", nom_arabe="أحمد")
        # The wallet hangs off the partner; the person is the identity above it.
        cls.student = cls.person.partner_id
        cls.monthly = cls.env["product.product"].create(
            {
                "name": "Monthly Meal Plan",
                "type": "service",
                "list_price": 12000.0,
                "meal_credits": 25,
                "meal_validity_days": 30,
            }
        )
        cls.weekly = cls.env["product.product"].create(
            {
                "name": "Weekly Meal Plan",
                "type": "service",
                "list_price": 3000.0,
                "meal_credits": 6,
                "meal_validity_days": 7,
            }
        )

    def test_purchase_grants_credits_and_validity(self):
        sub = self.student._grant_meal_credits(self.monthly)
        today = fields.Date.context_today(self.student)

        self.assertEqual(sub.credits_total, 25)
        self.assertEqual(sub.credits_used, 0)
        self.assertEqual(sub.credits_remaining, 25)
        self.assertEqual(sub.state, "active")
        self.assertEqual(sub.date_start, today)
        # A 30-day plan bought today is usable today through day 30.
        self.assertEqual(sub.date_end, today + timedelta(days=29))
        self.assertEqual(self.student.meal_credits_remaining, 25)

        ledger = self.env["his.meal.transaction"].search([("partner_id", "=", self.student.id)])
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger.type, "purchase")
        self.assertEqual(ledger.credits, 25)
        self.assertEqual(ledger.balance_after, 25)

    def test_every_credit_is_spendable_and_then_it_stops(self):
        self.student._grant_meal_credits(self.monthly)

        for expected_left in range(24, -1, -1):
            self.student._consume_meal_credit()
            self.assertEqual(self.student.meal_credits_remaining, expected_left)

        ledger_before = self.env["his.meal.transaction"].search_count([("partner_id", "=", self.student.id)])
        # The 26th meal is refused, and refusing it writes nothing.
        with self.assertRaises(UserError):
            self.student._consume_meal_credit()
        self.assertEqual(
            self.env["his.meal.transaction"].search_count([("partner_id", "=", self.student.id)]),
            ledger_before,
        )
        self.assertEqual(self.student.meal_credits_remaining, 0)

    def test_expired_subscription_is_not_edible(self):
        sub = self.student._grant_meal_credits(self.weekly).with_context(his_meal_ledger=LEDGER)
        sub.write(
            {
                "date_start": fields.Date.context_today(self.student) - timedelta(days=30),
                "date_end": fields.Date.context_today(self.student) - timedelta(days=1),
            }
        )

        self.assertEqual(sub.credits_remaining, 6, "the credits are still there")
        self.assertEqual(self.student.meal_credits_remaining, 0, "but none of them count")
        with self.assertRaises(UserError):
            self.student._consume_meal_credit()

    def test_soonest_to_expire_is_drained_first(self):
        """Otherwise a student loses credits that were about to expire."""
        long_sub = self.student._grant_meal_credits(self.monthly)
        short_sub = self.student._grant_meal_credits(self.weekly)
        self.assertLess(short_sub.date_end, long_sub.date_end)

        self.student._consume_meal_credit()

        self.assertEqual(short_sub.credits_used, 1)
        self.assertEqual(long_sub.credits_used, 0)
        self.assertEqual(self.student.meal_credits_remaining, 30)

    def test_balance_cannot_go_negative_even_by_hand(self):
        """The database refuses it, not just the Python."""
        sub = self.student._grant_meal_credits(self.weekly)
        with self.assertRaises(psycopg2.errors.CheckViolation), mute_logger("odoo.sql_db"), self.cr.savepoint():
            # The ledger's own context, so the Python guard lets it through and
            # it is the CHECK constraint that has to say no.
            sub.with_context(his_meal_ledger=LEDGER).credits_used = sub.credits_total + 1
            sub.flush_recordset()

    def test_a_counter_cannot_be_rewritten_outside_the_ledger(self):
        """Audit S-4: an officer typed 1 -> 500 and no ledger line was written.

        `readonly` on the field is display only. Refused even in sudo: the only
        writer of these counters is `_consume_meal_credit`, which logs.
        """
        sub = self.student._grant_meal_credits(self.weekly)
        officer = self.env["res.users"].create(
            {
                "name": "Officier S4",
                "login": "officier.s4.test",
                "group_ids": [Command.link(self.env.ref("his_meal_management.group_meal_officer").id)],
            }
        )
        for field in ("credits_total", "credits_used"):
            for env_sub in (sub.with_user(officer), sub.sudo()):
                with self.assertRaises(UserError), self.cr.savepoint():
                    env_sub.write({field: 3})
        self.assertEqual(sub.credits_total, 6)
        self.assertEqual(sub.credits_used, 0)
        # Everything else an officer does to a subscription still works.
        sub.with_user(officer).action_cancel()
        self.assertEqual(sub.state, "cancelled")

    def test_an_officer_cannot_bypass_the_ledger_or_move_a_plan(self):
        sub = self.student._grant_meal_credits(self.weekly)
        officer = new_test_user(
            self.env, login="officier.ledger", groups="base.group_user,his_meal_management.group_meal_officer"
        )
        other = make_person(self.env, "Autre Porteur").partner_id
        officer_sub = sub.with_user(officer)
        for vals in (
            {"credits_total": 500},
            {"credits_remaining": 500},
            {"partner_id": other.id},
            {"product_id": self.monthly.id},
            {"state": "cancelled"},
            {"date_end": "2099-12-31"},
        ):
            with self.subTest(vals), self.assertRaises(UserError), self.cr.savepoint():
                officer_sub.with_context(his_meal_ledger=True).write(vals)
        self.assertEqual((sub.partner_id, sub.credits_total, sub.state), (self.student, 6, "active"))

    def test_the_nightly_cron_still_expires_a_plan(self):
        sub = self.student._grant_meal_credits(self.weekly)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE his_meal_subscription SET date_start = date_start - 100, date_end = date_end - 100 WHERE id = %s",
            [sub.id],
        )
        self.env.invalidate_all()
        self.assertEqual(sub.state, "active")
        self.env["his.meal.subscription"]._cron_expire_subscriptions()
        self.assertEqual(sub.state, "expired")

    def test_the_people_register_does_not_reach_the_wallet(self):
        """his.person forwards what it is given to the partner, in sudo."""
        sub = self.student._grant_meal_credits(self.weekly)
        hr = new_test_user(
            self.env, login="rh.repas", groups="base.group_user,his_person_core.group_his_person_manager"
        )
        person = self.student.his_person_ids[:1].with_user(hr)
        ledger = self.env["his.meal.transaction"].search_count([])
        for vals in (
            {"meal_subscription_ids": [Command.create({"credits_total": 500})]},
            {"meal_subscription_ids": [Command.update(sub.id, {"date_end": "2099-12-31"})]},
            {"meal_subscription_ids": [Command.delete(sub.id)]},
            {"meal_transaction_ids": [Command.create({"type": "adjust", "credits": 9, "balance_after": 9})]},
        ):
            with self.subTest(vals), self.assertRaises(UserError), self.cr.savepoint():
                person.write(vals)
        self.assertEqual(self.student.meal_credits_remaining, 6)
        self.assertEqual(self.env["his.meal.transaction"].search_count([]), ledger)

    def test_personal_defaults_do_not_enter_the_ledger(self):
        officer = new_test_user(
            self.env, login="officier.defaut", groups="base.group_user,his_meal_management.group_meal_officer"
        )
        Default = self.env["ir.default"].with_user(officer)
        Default.set("his.meal.subscription", "credits_used", 5, user_id=True)
        Default.set("his.meal.subscription", "state", "cancelled", user_id=True)
        Default.set("his.meal.transaction", "date", "2020-01-01 08:00:00", user_id=True)
        self.env["his.meal.card"].create({"partner_id": self.student.id, "code": card_uid(78)})
        self.env["his.meal.adjust.wizard"].with_user(officer).create(
            {"partner_id": self.student.id, "credits": 10, "reason": "x"}
        ).action_apply()
        line = self.student.meal_transaction_ids
        self.assertEqual((line.credits, line.date.date()), (10, fields.Date.today()))
        self.assertEqual(self.student.meal_credits_remaining, 10)

    def test_cancelling_a_plan_leaves_a_ledger_line(self):
        kept = self.student._grant_meal_credits(self.monthly)
        sub = self.student._grant_meal_credits(self.weekly)
        officer = new_test_user(
            self.env, login="officier.cancel", groups="base.group_user,his_meal_management.group_meal_officer"
        )
        sub.with_user(officer).action_cancel()
        line = sub.transaction_ids.filtered(lambda t: t.type == "adjust")
        self.assertEqual((line.credits, line.user_id), (-6, officer))
        self.assertEqual(line.balance_after, kept.credits_remaining)
        sub.with_user(officer).action_cancel()  # already cancelled: nothing more to log
        self.assertEqual(len(sub.transaction_ids.filtered(lambda t: t.type == "adjust")), 1)

    def test_a_real_officer_can_grant_and_take_back_through_the_wizard(self):
        """The wizard is the sanctioned door, so it must open for a real officer.

        It did not: the officer holds no create right on subscriptions, and the
        grant branch created one as the officer. Every other test ran it as the
        superuser, which is why nobody saw it.
        """
        officer = self.env["res.users"].create(
            {
                "name": "Officier Wizard",
                "login": "officier.wizard.test",
                "group_ids": [Command.link(self.env.ref("his_meal_management.group_meal_officer").id)],
            }
        )
        Wizard = self.env["his.meal.adjust.wizard"].with_user(officer)
        Wizard.create({"partner_id": self.student.id, "credits": 3, "reason": "geste"}).action_apply()
        Wizard.create({"partner_id": self.student.id, "credits": -1, "reason": "erreur"}).action_apply()

        self.assertEqual(self.student.meal_credits_remaining, 2)
        adjusts = self.env["his.meal.transaction"].search(
            [("partner_id", "=", self.student.id), ("type", "=", "adjust")]
        )
        self.assertEqual(sorted(adjusts.mapped("credits")), [-1, 3])
        self.assertEqual(adjusts.user_id, officer, "the ledger names the officer, not the superuser")

    def test_an_officer_does_not_correct_their_own_wallet(self):
        groups = "base.group_user,his_meal_management.group_meal_officer"
        mine = make_person(self.env, "Officier Repas", type_personne="employe").partner_id
        officer = new_test_user(self.env, login="officier.soi", groups=groups, partner_id=mine.id)
        wallets = [(officer, mine)]
        late = new_test_user(self.env, login="officier.tard", groups=groups)
        employee = self.env["hr.employee"].create({"name": "Officier Contact"})
        if "person_id" in employee:  # his_hr_base: the wallet hangs off the employee's person record
            # The login came after the employee record: its contact is not the one holding the wallet.
            employee.user_id = late
            self.assertNotEqual(employee.person_id.partner_id, late.partner_id)
            wallets.append((late, employee.person_id.partner_id))
        for user, wallet in wallets:
            Wizard = self.env["his.meal.adjust.wizard"].with_user(user)
            for amount in (5, -1):
                with self.subTest(user.login, amount=amount), self.assertRaisesRegex(UserError, "your own meal"):
                    Wizard.create({"partner_id": wallet.id, "credits": amount, "reason": "x"}).action_apply()
            self.assertFalse(wallet.meal_transaction_ids)
        self.env["his.meal.adjust.wizard"].with_user(late).create(
            {"partner_id": mine.id, "credits": 5, "reason": "colleague"}
        ).action_apply()
        self.assertEqual(mine.meal_credits_remaining, 5)

    def test_half_a_credit_can_be_spent_and_the_constraint_still_holds(self):
        """A 300 DA meal costs 0.5, so the balance has to carry halves."""
        self.student._grant_meal_credits(self.weekly)

        self.student._consume_meal_credit(amount=0.5)
        self.assertEqual(self.student.meal_credits_remaining, 5.5)

        # Twelve halves is six credits: the last one empties it exactly, and
        # the thirteenth is refused.
        for _i in range(11):
            self.student._consume_meal_credit(amount=0.5)
        self.assertEqual(self.student.meal_credits_remaining, 0.0)
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=0.5)

    def test_a_meal_can_be_paid_from_two_subscriptions_at_once(self):
        """The case that a per-meal loop could not express.

        A student with half a credit left on an expiring plan and a full one on
        a later plan can still eat a 600 DA meal: it takes the 0.5 that would
        otherwise be lost, then the rest from the next.
        """
        short_sub = self.student._grant_meal_credits(self.weekly)
        long_sub = self.student._grant_meal_credits(self.monthly)
        self.assertLess(short_sub.date_end, long_sub.date_end)

        # Drain the expiring plan down to exactly half a credit.
        self.student._consume_meal_credit(amount=5.5)
        self.assertEqual(short_sub.credits_remaining, 0.5)

        self.student._consume_meal_credit(amount=1.0)

        self.assertEqual(short_sub.credits_remaining, 0.0, "the expiring half went first")
        self.assertEqual(long_sub.credits_remaining, 24.5, "the rest came from the next plan")
        self.assertEqual(self.student.meal_credits_remaining, 24.5)

        # One ledger line per subscription touched, so the split is visible.
        split = self.env["his.meal.transaction"].search(
            [
                ("partner_id", "=", self.student.id),
                ("type", "=", "consume"),
            ],
            order="id desc",
            limit=2,
        )
        self.assertEqual(sorted(split.mapped("credits")), [-0.5, -0.5])

    def test_credits_with_no_end_date_never_expire(self):
        plan = self.env["product.product"].create(
            {
                "name": "Pack 300 - Monthly",
                "type": "service",
                "list_price": 6000.0,
                "meal_credits": 12.5,
                "meal_validity_days": 0,
            }
        )
        sub = self.student._grant_meal_credits(plan)

        self.assertFalse(sub.date_end, "zero validity means no end date at all")
        self.assertEqual(sub.state, "active")
        # Far enough back that any date-based expiry would have fired.
        sub.with_context(his_meal_ledger=LEDGER).date_start = fields.Date.context_today(self.student) - timedelta(
            days=900
        )
        sub._compute_state()
        self.assertEqual(sub.state, "active")
        self.assertEqual(self.student.meal_credits_remaining, 12.5)

        self.student._consume_meal_credit(amount=0.5)
        self.assertEqual(self.student.meal_credits_remaining, 12.0)

    def test_expiring_credits_are_spent_before_permanent_ones(self):
        """A dated plan must drain first, or the student loses it for nothing."""
        permanent = self.env["product.product"].create(
            {
                "name": "Permanent Pack",
                "type": "service",
                "meal_credits": 10.0,
                "meal_validity_days": 0,
            }
        )
        forever_sub = self.student._grant_meal_credits(permanent)
        dated_sub = self.student._grant_meal_credits(self.weekly)

        self.student._consume_meal_credit(amount=1.0)

        self.assertEqual(dated_sub.credits_used, 1.0, "the one with a deadline went first")
        self.assertEqual(forever_sub.credits_used, 0.0)

    def test_active_card_is_reachable_by_scanning_and_a_dead_one_is_not(self):
        card = self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-1",
            }
        )
        # This is what the POS 'client' barcode rule looks up.
        self.assertEqual(self.student.barcode, "HIS-TEST-CARD-1")
        self.assertEqual(
            self.env["res.partner"].search([("barcode", "=", "HIS-TEST-CARD-1")]),
            self.student,
        )

        card.action_block()
        self.assertFalse(self.student.barcode)
        self.assertFalse(self.env["res.partner"].search([("barcode", "=", "HIS-TEST-CARD-1")]))

    def test_deleting_a_card_stops_it_being_scannable(self):
        """Blocking a card was covered; deleting one was not, and leaked.

        Four people in the live database were still scannable by cards that had
        been deleted, because only create()/write() maintained the mirrored
        barcode. Deleting the record left the code on the person forever.
        """
        card = self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-DEL",
            }
        )
        self.assertEqual(self.student.barcode, "HIS-TEST-CARD-DEL")

        card.unlink()
        self.assertFalse(self.student.barcode)
        self.assertFalse(
            self.env["res.partner"].search([("barcode", "=", "HIS-TEST-CARD-DEL")]),
            "a deleted card must not leave the person scannable",
        )

    def test_deleting_a_retired_card_leaves_the_new_one_alone(self):
        """The replacement owns the barcode; deleting the old card is a no-op."""
        old = self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-OLD",
            }
        )
        old.action_block()
        new = self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-NEW",
            }
        )
        self.assertEqual(self.student.barcode, new.code)

        old.unlink()
        self.assertEqual(self.student.barcode, new.code)

    def test_replacing_a_lost_card_keeps_the_credits(self):
        card = self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-1",
            }
        )
        self.student._grant_meal_credits(self.monthly)
        self.student._consume_meal_credit(amount=8)
        self.assertEqual(self.student.meal_credits_remaining, 17)

        action = card.action_replace()
        self.assertEqual(card.state, "replaced")
        self.assertFalse(self.student.barcode, "the lost card stops working immediately")

        # The officer now taps the replacement card into the form the action opens.
        new_card = self.env["his.meal.card"].create(
            {
                "partner_id": action["context"]["default_partner_id"],
                "replaced_card_id": action["context"]["default_replaced_card_id"],
                "code": "HIS-TEST-CARD-9",
            }
        )

        self.assertEqual(new_card.replaced_card_id, card)
        self.assertEqual(self.student.barcode, new_card.code)
        self.assertEqual(self.student.meal_credits_remaining, 17, "credits follow the person")

    def test_a_student_holds_only_one_active_card(self):
        self.env["his.meal.card"].create(
            {
                "partner_id": self.student.id,
                "code": "HIS-TEST-CARD-1",
            }
        )
        with self.assertRaises(ValidationError):
            self.env["his.meal.card"].create(
                {
                    "partner_id": self.student.id,
                    "code": "HIS-TEST-CARD-2",
                }
            )

    def test_card_code_is_what_the_till_reads_as_a_card(self):
        # Recette P-11 : FIC-0001 etait accepte, et la caisse le lisait comme un article.
        with self.assertRaises(ValidationError):
            self.env["his.meal.card"].create({"partner_id": self.student.id, "code": "FIC-0001"})
        with self.assertRaises(ValidationError):
            self.env["his.meal.card"].create({"partner_id": self.student.id, "code": "099000001"})
        card = self.env["his.meal.card"].create({"partner_id": self.student.id, "code": card_uid(90)})
        nomenclature = self.env.ref("barcodes.default_barcode_nomenclature")
        self.assertEqual(nomenclature.parse_barcode(card.code)["type"], "client")
        self.assertEqual(nomenclature.parse_barcode("HIS-CARD-000001")["type"], "client")

    def test_ledger_is_append_only(self):
        self.student._grant_meal_credits(self.weekly)
        line = self.env["his.meal.transaction"].search([("partner_id", "=", self.student.id)])
        with self.assertRaises(UserError):
            line.credits = 999
        with self.assertRaises(UserError):
            line.unlink()

    def test_correction_is_logged_and_still_cannot_go_negative(self):
        self.student._grant_meal_credits(self.weekly)
        wizard = self.env["his.meal.adjust.wizard"].create(
            {
                "partner_id": self.student.id,
                "credits": -2,
                "reason": "meals never served",
            }
        )
        wizard.action_apply()

        self.assertEqual(self.student.meal_credits_remaining, 4)
        corrections = self.env["his.meal.transaction"].search(
            [
                ("partner_id", "=", self.student.id),
                ("type", "=", "adjust"),
            ]
        )
        # One line, not two: the ledger now writes a line per subscription the
        # amount is drawn from rather than one per credit, so a 2-credit
        # correction against a single plan is a single -2 line.
        self.assertEqual(len(corrections), 1)
        self.assertEqual(sum(corrections.mapped("credits")), -2)
        self.assertEqual(corrections[0].note, "meals never served")

        over = self.env["his.meal.adjust.wizard"].create(
            {
                "partner_id": self.student.id,
                "credits": -99,
                "reason": "too much",
            }
        )
        # All or nothing: a correction that runs out halfway must leave no trace,
        # which is what the rollback around the failing call proves.
        with self.assertRaises(UserError), self.cr.savepoint():
            over.action_apply()
        self.assertEqual(self.student.meal_credits_remaining, 4)


@tagged("post_install", "-at_install")
class TestMealCreditsAtThePos(EveryRoleAtOnce, AccountTestInvoicingCommon):
    """The POS hook is where credits really move, so it gets its own checks.

    Built on the accounting test base because creating a pos.config needs a
    chart of accounts and a bank journal.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Unlike the class above, this one runs as a real (non-superuser) user,
        # so the access rules apply. It needs POS administration to build a
        # config and a session, and the officer group to read the ledger back.
        cls.env.user.group_ids |= cls.env.ref("point_of_sale.group_pos_manager") | cls.env.ref(
            "his_meal_management.group_meal_officer"
        )
        cls.person = make_person(cls.env, "Ahmed", nom_arabe="أحمد")
        cls.student = cls.person.partner_id
        cls.monthly = cls.env["product.product"].create(
            {
                "name": "Monthly Meal Plan",
                "type": "service",
                "list_price": 12000.0,
                "meal_credits": 25,
                "meal_validity_days": 30,
                "available_in_pos": True,
            }
        )
        cls.daily_meal = cls.env["product.product"].create(
            {
                "name": "Meal 600",
                "type": "consu",
                "list_price": 600.0,
                "meal_credit_cost": 1.0,
                "available_in_pos": True,
            }
        )
        cls.meal_300 = cls.env["product.product"].create(
            {
                "name": "Meal 300",
                "type": "consu",
                "list_price": 300.0,
                "meal_credit_cost": 0.5,
                "available_in_pos": True,
            }
        )
        # Nothing meal-related is configured on the till any more: a meal is a
        # product carrying a cost, so a plain config serves both of the above.
        cls.config = cls.env["pos.config"].create({"name": "Test Restaurant"})
        cls.config.open_ui()
        cls.session = cls.config.current_session_id

    def _seed_credits(self):
        """Put a plan on the student the way the server does it.

        sudo() because nobody - not even an officer - may create a subscription
        directly; that is the point of the access rules.
        """
        return self.student.sudo()._grant_meal_credits(self.monthly)

    def _order(self, product, qty=1, price_unit=0.0, partner=None, discount=0.0):
        """A validated-looking order, straight to the hook under test."""
        paid = price_unit * qty * (1 - discount / 100)
        return self.env["pos.order"].create(
            {
                "company_id": self.env.company.id,
                "session_id": self.session.id,
                "partner_id": (partner or self.student).id if partner is not False else False,
                "amount_tax": 0.0,
                "amount_total": paid,
                "amount_paid": paid,
                "amount_return": 0.0,
                "lines": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "qty": qty,
                            "price_unit": price_unit,
                            "discount": discount,
                            "price_subtotal": paid,
                            "price_subtotal_incl": paid,
                        }
                    )
                ],
            }
        )

    def test_a_plan_sold_below_its_price_grants_nothing(self):
        """Audit S-5: the till checked the meal's price but never the plan's.

        A plan at 0, or a plan at its price with the discount button pressed,
        handed over the full credits as an ordinary purchase. Refusing rolls the
        whole order back, like a meal with no card on it.
        """
        for price, discount in ((0.0, 0.0), (12000.0, 100.0), (12000.0, 50.0), (6000.0, 0.0)):
            order = self._order(self.monthly, price_unit=price, discount=discount)
            with self.assertRaises(UserError), self.cr.savepoint():
                order._apply_meal_credits()
        self.assertFalse(self.env["his.meal.subscription"].search([("partner_id", "=", self.student.id)]))
        self.assertEqual(self.student.meal_credits_remaining, 0)

    def test_selling_a_plan_grants_the_credits(self):
        order = self._order(self.monthly, price_unit=12000.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 25)
        sub = self.env["his.meal.subscription"].search([("partner_id", "=", self.student.id)])
        self.assertEqual(len(sub), 1)
        self.assertEqual(sub.pos_order_id, order)

    def test_a_free_meal_line_spends_exactly_one_credit(self):
        self._seed_credits()
        order = self._order(self.daily_meal, qty=1, price_unit=0.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 24)
        line = self.env["his.meal.transaction"].search([("pos_order_id", "=", order.id), ("type", "=", "consume")])
        self.assertEqual(len(line), 1)
        self.assertEqual(line.credits, -1)
        self.assertEqual(line.balance_after, 24)
        self.assertEqual(line.config_id, self.config, "the ledger records where it happened")
        self.assertEqual(line.user_id, self.env.user, "and who was at the till")

    def test_a_paying_customer_does_not_touch_anyones_balance(self):
        """The same product at its real price is a walk-in sale, not a credit."""
        self._seed_credits()
        order = self._order(self.daily_meal, qty=1, price_unit=600.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 25)
        self.assertFalse(self.env["his.meal.transaction"].search([("pos_order_id", "=", order.id)]))

    def test_a_resynced_order_does_not_charge_twice(self):
        self._seed_credits()
        order = self._order(self.daily_meal, qty=1, price_unit=0.0)
        order._apply_meal_credits()
        order._apply_meal_credits()
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 24)

    def test_a_student_with_no_credits_cannot_be_served(self):
        order = self._order(self.daily_meal, qty=1, price_unit=0.0)
        with self.assertRaises(UserError), self.cr.savepoint():
            order._apply_meal_credits()
        self.assertFalse(self.env["his.meal.transaction"].search([("pos_order_id", "=", order.id)]))

    def test_the_300_meal_takes_half_a_credit(self):
        self._seed_credits()
        order = self._order(self.meal_300, qty=1, price_unit=0.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 24.5)
        line = self.env["his.meal.transaction"].search([("pos_order_id", "=", order.id), ("type", "=", "consume")])
        self.assertEqual(line.credits, -0.5)
        self.assertEqual(
            line.product_id,
            self.meal_300,
            "the ledger has to name which meal was served, now there are two",
        )

    def test_quantity_multiplies_the_cost(self):
        """Three 300 DA meals on one ticket are 1.5 credits, not three."""
        self._seed_credits()
        order = self._order(self.meal_300, qty=3, price_unit=0.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 23.5)

    def test_a_ticket_mixing_both_meals_is_charged_for_both(self):
        self._seed_credits()
        order = self.env["pos.order"].create(
            {
                "company_id": self.env.company.id,
                "session_id": self.session.id,
                "partner_id": self.student.id,
                "amount_tax": 0.0,
                "amount_total": 0.0,
                "amount_paid": 0.0,
                "amount_return": 0.0,
                "lines": [
                    Command.create(
                        {
                            "product_id": self.meal_300.id,
                            "qty": 1,
                            "price_unit": 0.0,
                            "price_subtotal": 0.0,
                            "price_subtotal_incl": 0.0,
                        }
                    ),
                    Command.create(
                        {
                            "product_id": self.daily_meal.id,
                            "qty": 1,
                            "price_unit": 0.0,
                            "price_subtotal": 0.0,
                            "price_subtotal_incl": 0.0,
                        }
                    ),
                ],
            }
        )
        order._apply_meal_credits()

        # 0.5 + 1 = 1.5 off a 25-credit plan.
        self.assertEqual(self.student.meal_credits_remaining, 23.5)
        served = self.env["his.meal.transaction"].search(
            [
                ("pos_order_id", "=", order.id),
                ("type", "=", "consume"),
            ]
        )
        self.assertEqual(
            sorted(served.mapped("product_id.name")),
            ["Meal 300", "Meal 600"],
        )

    def test_any_till_serves_a_meal_with_nothing_configured(self):
        """The Cafeteria could not serve anything while a meal was a field on
        pos.config that only the Restaurant had filled."""
        self._seed_credits()
        plain_till = self.env["pos.config"].create({"name": "Test Cafeteria"})
        plain_till.open_ui()
        order = self._order(self.daily_meal, qty=1, price_unit=0.0)
        order.session_id = plain_till.current_session_id
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 24)

    def test_a_meal_without_a_student_is_refused(self):
        order = self._order(self.daily_meal, qty=1, price_unit=0.0, partner=False)
        with self.assertRaises(UserError), self.cr.savepoint():
            order._apply_meal_credits()

    def test_the_meal_product_stays_sellable_at_the_till(self):
        """It must not be a POS "special" product.

        POS hides every special product from the grid (getExcludedProductIds in
        pos_store.js), which is right for a tip or a discount and wrong here: a
        person with no credits pays the normal price for exactly this product, so
        the cashier has to be able to find it.
        """
        self.assertNotIn(
            self.daily_meal,
            self.config._get_special_products(),
            "marking the meal product special would hide it from the cashier",
        )

    def test_two_meals_on_one_order_spend_two_credits(self):
        self._seed_credits()
        order = self._order(self.daily_meal, qty=2, price_unit=0.0)
        order._apply_meal_credits()

        self.assertEqual(self.student.meal_credits_remaining, 23)
        self.assertEqual(
            self.env["his.meal.transaction"].search_count([("pos_order_id", "=", order.id), ("type", "=", "consume")]),
            2,
            "one ledger line per meal, not one per order",
        )


@tagged("post_install", "-at_install")
class TestWalletReaders(TransactionCase):
    def test_wallet_and_card_not_read_by_every_contact_reader(self):
        """Solde et carte : la caisse, la restauration et la gestion des personnes."""
        student = make_person(self.env, "Lina").partner_id
        reader = self.env["res.users"].create(
            {
                "name": "Contact Reader",
                "login": "zz_wallet_reader",
                "group_ids": [
                    Command.set([self.env.ref("base.group_user").id, self.env.ref("base.group_partner_manager").id])
                ],
            }
        )
        self.env["ir.rule"].create(
            {
                "name": "all contacts (test)",
                "model_id": self.env.ref("base.model_res_partner").id,
                "groups": [Command.link(self.env.ref("base.group_partner_manager").id)],
                "domain_force": "[(1, '=', 1)]",
            }
        )
        self.assertEqual(student.with_user(reader).name, student.name)
        for name in ("meal_credits_remaining", "meal_active_plan"):
            with self.assertRaises(AccessError, msg=name):
                student.with_user(reader).read([name])
        cashier = self.env["res.users"].create(
            {
                "name": "Cashier",
                "login": "zz_wallet_cashier",
                "group_ids": [
                    Command.set(
                        [self.env.ref("base.group_user").id, self.env.ref("his_meal_management.group_meal_cashier").id]
                    )
                ],
            }
        )
        student.with_user(cashier).read(["meal_credits_remaining", "meal_active_plan"])


@tagged("post_install", "-at_install")
class TestMealPersonAttributes(TransactionCase):
    """What this module still says about a person, now that the socle owns identity.

    The matricule's format, uniqueness and write-once rules used to be tested
    here. They are his_person_core's rules now, and its own suite tests them
    more thoroughly than this one ever did — it verifies the check digit, which
    this module deliberately refused to compute. Re-testing them here would
    duplicate a contract we no longer own, and duplicated tests rot in exactly
    the way duplicated code does.

    What is left is what this module actually added: the academic attributes and
    the faculty referential, plus the one rule that matters at the till — that
    identity never gates a meal.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plan = cls.env["product.product"].create(
            {
                "name": "Monthly Meal Plan",
                "type": "service",
                "list_price": 12000.0,
                "meal_credits": 25,
                "meal_validity_days": 30,
            }
        )

    def _person(self, **vals):
        name = vals.pop("name", "Test Person")
        vals.setdefault("nom_arabe", "شخص")
        return make_person(self.env, name, **vals)

    # --- identity belongs to the socle now -------------------------------
    def test_this_module_owns_no_identity_field(self):
        """The fields moved to his.person; leaving copies behind is the bug.

        A second column holding the same fact is how a person ends up with two
        matricules and, eventually, two wallets. This asserts the split stayed
        clean rather than trusting that it did.
        """
        partner_fields = self.env["res.partner"]._fields
        for name in (
            "matricule_institutionnel",
            "nom_arabe",
            "type_personne",
            "statut",
            "email_institutionnel",
            "email_personnel",
        ):
            self.assertNotIn(
                name,
                partner_fields,
                "%s is still on res.partner: identity belongs to his_person_core" % name,
            )

    def test_this_module_owns_no_matricule_sequence(self):
        """One counter in the group. Two would collide on a lifetime identifier."""
        self.assertFalse(
            self.env["ir.sequence"]
            .sudo()
            .search_count([("code", "in", ("his.matricule", "hr.employee.matricule.institutionnel"))]),
        )

    def test_a_person_gets_a_matricule_from_the_socle(self):
        person = self._person()
        self.assertRegex(person.matricule_institutionnel, r"^HIS-\d{4}-\d{6}-[0-9X]$")

    # --- the academic attributes this module adds ------------------------
    def test_an_academic_rank_only_applies_to_a_teacher(self):
        with self.assertRaises(ValidationError):
            self._person(type_personne="etudiant", rang_academique="PROF")
        teacher = self._person(type_personne="enseignant", rang_academique="PROF")
        self.assertEqual(teacher.rang_academique, "PROF")

    def test_the_six_faculty_codes_are_seeded(self):
        codes = set(self.env["his.faculty"].search([]).mapped("code"))
        self.assertEqual(codes, {"MI", "SEGC", "DSP", "SHS", "ST", "EDU"})

    def test_edu_is_flagged_as_unconfirmed(self):
        """The source document records that no catalogue was received for EDU."""
        edu = self.env["his.faculty"].search([("code", "=", "EDU")])
        self.assertFalse(edu.name_confirmed)

    def test_a_person_can_belong_to_more_than_one_faculty(self):
        """Section 3 requires many-to-many; a single field would lose this."""
        faculties = self.env["his.faculty"].search([("code", "in", ("MI", "ST"))])
        person = self._person(faculty_ids=[Command.set(faculties.ids)])
        self.assertEqual(set(person.faculty_ids.mapped("code")), {"MI", "ST"})

    # --- no wallet without an identity -----------------------------------
    def test_a_card_cannot_be_issued_to_an_unregistered_contact(self):
        """The officer holds no rights on his.person, but core Odoo lets any
        internal user create a plain contact. Without this guard that is a back
        door to a card holder outside the referential."""
        stranger = self.env["res.partner"].create({"name": "Walk-in"})
        with self.assertRaises(ValidationError):
            self.env["his.meal.card"].create(
                {
                    "partner_id": stranger.id,
                    "code": card_uid(40),
                }
            )

    def test_credits_cannot_be_granted_to_an_unregistered_contact(self):
        """Same gate from the POS side: selling a plan opens a balance too."""
        stranger = self.env["res.partner"].create({"name": "Walk-in"})
        with self.assertRaises(ValidationError):
            stranger._grant_meal_credits(self.plan)

    # --- identity gates nothing at the till ------------------------------
    def test_a_teacher_can_hold_a_card_and_eat(self):
        """Anyone holding a card eats, whatever their role."""
        teacher = self._person(
            name="Prof Karim",
            type_personne="enseignant",
            rang_academique="MCA",
        )
        partner = teacher.partner_id
        card = self.env["his.meal.card"].create(
            {
                "partner_id": partner.id,
                "code": card_uid(41),
            }
        )
        self.assertEqual(partner.barcode, card.code)

        partner._grant_meal_credits(self.plan)
        partner._consume_meal_credit()
        self.assertEqual(partner.meal_credits_remaining, 24)

    def test_the_balance_reads_off_the_person_through_delegation(self):
        """No mirrored field: the person sees the partner's wallet directly.

        This is what buys the whole refactor — the wallet stayed on res.partner
        where the barcode and the POS need it, and the person form still shows a
        balance without a single duplicated field.
        """
        person = self._person()
        self.env["his.meal.card"].create(
            {
                "partner_id": person.partner_id.id,
                "code": card_uid(42),
            }
        )
        person.partner_id._grant_meal_credits(self.plan)
        self.assertEqual(person.meal_credits_remaining, 25)
        self.assertEqual(person.meal_card_code, card_uid(42))

    def test_archiving_a_person_archives_the_contact(self):
        """One state, not two: `statut` is gone, `active` is delegated."""
        person = self._person()
        self.assertTrue(person.partner_id.active)
        person.active = False
        self.assertFalse(person.partner_id.active)

    def test_a_plain_contact_is_not_forced_through_the_person_rules(self):
        """A supplier is not a HIS person and must stay creatable.

        This is why the socle uses delegation instead of putting identity on
        res.partner: this contact carries no matricule and no person type, and
        nothing in the system asks it to.
        """
        company = self.env["res.partner"].create({"name": "Some Supplier", "is_company": True})
        self.assertFalse(company.his_person_ids)


@tagged("post_install", "-at_install")
class TestRfidScanning(TransactionCase):
    """The scanning contract, pinned against Odoo's own barcode parser.

    These are real UIDs off real cards. The reader types the ten digits and an
    Enter, so as far as Odoo is concerned it is a barcode scanner — which means a
    single `barcode.rule` is the entire hardware integration, and these tests are
    what stop someone "simplifying" its pattern back into a bug.
    """

    # Les UID sont reels - c'est ce qui donne sa valeur au test, ils sortent
    # vraiment du lecteur. Les noms qui les accompagnaient ont ete retires :
    # un numero de badge colle a un nom, c'est une donnee personnelle, et le
    # .gitignore de ce depot l'interdit noir sur blanc. Aucun test ne s'en
    # servait, ils n'etaient que la valeur du dictionnaire.
    REAL_UIDS = {
        "0007197786": "carte A",
        "0001063810": "carte B",
        "0007089073": "carte C",
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.nomenclature = cls.env.ref("barcodes.default_barcode_nomenclature")

    def _parse(self, code):
        return self.nomenclature.parse_barcode(code)

    def test_a_real_card_uid_is_recognised_as_a_customer(self):
        for uid in self.REAL_UIDS:
            with self.subTest(uid=uid):
                self.assertEqual(
                    self._parse(uid)["type"],
                    "client",
                    f"{uid} must route to the customer lookup, not the product catalogue",
                )

    def test_the_rule_beats_the_lot_and_product_rules(self):
        """A UID starting '10' would hit the Lot rule at sequence 80.

        None of the three real cards happens to start that way, which is exactly
        why this is tested: sitting below sequence 80 the rule would look correct
        today and fail on some future card.
        """
        self.assertEqual(self._parse("1012345678")["type"], "client")

    def test_a_thirteen_digit_product_barcode_still_reads_as_a_product(self):
        """The catalogue must not be hijacked. This is what the trailing $ buys."""
        self.assertEqual(self._parse("5449000000996")["type"], "product")

    def test_neither_shorter_nor_longer_numbers_are_claimed(self):
        for code in ("12345678", "123456789", "12345678901"):
            with self.subTest(code=code):
                self.assertNotEqual(
                    self._parse(code)["type"],
                    "client",
                    f"{code} is not a 10-digit UID and must not be treated as a card",
                )

    def test_the_parsed_code_is_handed_over_intact(self):
        """POS looks the partner up by `code`, so it must survive parsing whole."""
        parsed = self._parse("0001063810")
        self.assertEqual(parsed["code"], "0001063810")

    def test_a_uid_resolves_to_its_person_the_way_pos_resolves_it(self):
        """Reproduces `_barcodePartnerAction`: search res.partner on barcode."""
        person = make_person(self.env, "Porteur Un").partner_id
        uid = card_uid(1)
        self.env["his.meal.card"].create({"partner_id": person.id, "code": uid})

        self.assertEqual(person.barcode, uid)
        self.assertEqual(self.env["res.partner"].search([("barcode", "=", uid)]), person)

    def test_leading_zeros_are_not_lost(self):
        """0001063810 is not 1063810. Losing a zero loses the person."""
        person = make_person(self.env, "Porteur Deux").partner_id
        uid = card_uid(2)  # 0000900002
        card = self.env["his.meal.card"].create({"partner_id": person.id, "code": uid})

        self.assertEqual(card.code, uid)
        self.assertEqual(person.barcode, uid)
        self.assertFalse(
            self.env["res.partner"].search([("barcode", "=", uid.lstrip("0"))]),
            "the un-padded number must not find anybody",
        )

    def test_replacing_a_card_asks_for_a_tap_instead_of_inventing_a_code(self):
        """An RFID code cannot be minted: it has to be read off the new card."""
        person = make_person(self.env, "Porteur Un").partner_id
        card = self.env["his.meal.card"].create(
            {
                "partner_id": person.id,
                "code": card_uid(3),
            }
        )

        action = card.action_replace()

        self.assertEqual(card.state, "replaced")
        self.assertFalse(person.barcode, "the retired card stops being scannable at once")
        self.assertFalse(
            person.meal_card_ids.filtered(lambda c: c.state == "active"),
            "no card is created until a real one is tapped",
        )
        self.assertEqual(action["res_model"], "his.meal.card")
        self.assertNotIn("res_id", action)
        self.assertEqual(action["context"]["default_partner_id"], person.id)
        self.assertEqual(action["context"]["default_replaced_card_id"], card.id)


@tagged("post_install", "-at_install")
class TestBadgeFromIdentity(TransactionCase):
    """The badge is issued through the card, whichever screen writes it.

    his_person_core declares `numero_carte` as a plain Char and its README says
    that field must be replaced by a model with a lifecycle before the wallet
    stores money. This module is that model, so the field is taken over here:
    same name, same label, same unique constraint, computed from the person's
    active card and writable through an inverse.

    These tests pin both directions and the till's two lookups. His own suite
    pins the rest — this one does not re-test his rules.
    """

    def _person(self, name="Badge Person", **vals):
        return make_person(self.env, name, **vals)

    def test_writing_a_badge_issues_a_card(self):
        person = self._person()
        person.numero_carte = card_uid(50)

        card = person.partner_id.meal_card_ids
        self.assertEqual(len(card), 1, "one badge, one card")
        self.assertEqual(card.code, card_uid(50))
        self.assertEqual(card.state, "active")
        self.assertEqual(
            person.partner_id.barcode,
            card_uid(50),
            "the till resolves a scan through the contact's barcode",
        )

    def test_changing_a_badge_replaces_the_card_and_keeps_the_old_one(self):
        """The half a plain Char could not do.

        Overwriting a text field loses the previous number. Here the old card is
        retired and kept, which is what lets anyone answer which card was valid
        when a disputed meal was served — the question his README says must be
        answerable before the wallet holds money.
        """
        person = self._person()
        person.numero_carte = card_uid(51)
        first = person.partner_id.meal_card_ids

        person.numero_carte = card_uid(52)

        cards = person.partner_id.meal_card_ids
        self.assertEqual(len(cards), 2, "the previous card must survive")
        self.assertEqual(first.state, "replaced")
        active = cards.filtered(lambda c: c.state == "active")
        self.assertEqual(active.code, card_uid(52))
        self.assertEqual(active.replaced_card_id, first, "the chain is recorded")
        self.assertEqual(person.numero_carte, card_uid(52))
        self.assertEqual(person.partner_id.barcode, card_uid(52))

    def test_clearing_the_badge_stops_it_being_scannable(self):
        person = self._person()
        person.numero_carte = card_uid(53)
        person.numero_carte = False

        self.assertEqual(person.partner_id.meal_card_ids.state, "blocked")
        self.assertFalse(person.partner_id.barcode)
        self.assertFalse(
            self.env["res.partner"].search([("barcode", "=", card_uid(53))]),
            "a cleared badge must not find anybody",
        )

    def test_a_badge_cannot_be_held_by_two_people(self):
        self._person("First").numero_carte = card_uid(54)
        second = self._person("Second")
        with self.assertRaises(Exception), mute_logger("odoo.sql_db"), self.cr.savepoint():
            second.numero_carte = card_uid(54)

    def test_tapping_a_card_updates_the_person(self):
        """The other direction: the Cards screen is the officer's entry point."""
        person = self._person()
        self.env["his.meal.card"].create(
            {
                "partner_id": person.partner_id.id,
                "code": card_uid(55),
            }
        )
        self.assertEqual(person.numero_carte, card_uid(55))

    def test_the_employee_badge_id_follows_the_same_card(self):
        """One physical card: attendance, door access and meals read one number.

        hr.employee.barcode is a stored related to person_id.numero_carte, so
        the chain is card -> person -> employee. If it ever broke, a badge the
        till accepts would be refused at the attendance reader.

        Skipped when nothing wires the employee half: this module has no
        business depending on HR just to serve meals, so it asserts the chain
        only where the chain exists.

        The guard tests the wiring, not the presence of hr.employee. Checking
        `'hr.employee' in self.env` was too weak - core hr is installed the
        moment anything pulls it in, while `barcode` stays core's own loose
        Char. It is his_hr_base that makes it a related on the person's badge,
        and on a database carrying an older his_hr_base this test was failing
        for something this module does not own.
        """
        barcode = self.env["hr.employee"]._fields.get("barcode") if "hr.employee" in self.env else None
        related = getattr(barcode, "related", None) if barcode else None
        if related not in ("person_id.numero_carte", ("person_id", "numero_carte")):
            self.skipTest(
                "hr.employee.barcode is not related to the person's badge: his_hr_base is absent or predates that link"
            )
        employee = self.env["hr.employee"].sudo().create({"name": "Badge Employee"})
        employee.person_id.numero_carte = card_uid(56)

        self.assertEqual(employee.barcode, card_uid(56))
        self.assertEqual(
            employee.person_id.partner_id.meal_card_ids.code,
            card_uid(56),
            "the employee's badge is a real card, not a loose string",
        )

    def test_the_till_finds_a_student_by_name_and_by_badge(self):
        """Exactly the two queries the POS itself runs.

        point_of_sale/.../partner_list.js `_getSearchFields` returns
        complete_name and barcode for a typed query, and product_screen.js
        `_getPartnerByBarcode` searches barcode for a tapped one. Both resolve
        res.partner, which is why the badge is mirrored there.
        """
        person = self._person("Meriem Zerrouki")
        person.numero_carte = card_uid(57)
        partner = person.partner_id

        self.assertIn(
            partner,
            self.env["res.partner"].search([("complete_name", "ilike", "Zerrouki")]),
            "typing a name at the till must find the person",
        )
        self.assertIn(
            partner,
            self.env["res.partner"].search([("barcode", "=", card_uid(57))]),
            "typing or scanning a badge at the till must find the person",
        )


@tagged("post_install", "-at_install")
class TestTheShippedOffer(TransactionCase):
    """The six packages and the two meals, as the price sheet defines them.

    These numbers are the product, not an implementation detail: getting one
    wrong overcharges or undercharges a student, and nothing else in the suite
    would notice. There used to be a class here testing the hook that wired one
    meal to the Restaurant till; a meal is now identified by its own cost, so
    every till serves every meal and there is no wiring left to check.
    """

    # xml id -> (price, credits granted). One credit is one 600 DA meal.
    PLANS = {
        "product_plan_300_weekly": (1500.0, 3.0),
        "product_plan_300_monthly": (6000.0, 12.5),
        "product_plan_300_semester": (18000.0, 40.0),
        "product_plan_weekly": (3000.0, 6.0),
        "product_plan_monthly": (12000.0, 25.0),
        "product_plan_semester": (36000.0, 80.0),
    }

    def test_every_package_grants_what_the_price_sheet_says(self):
        for xml_id, (price, credits) in self.PLANS.items():  # pylint: disable=redefined-builtin
            plan = self.env.ref(f"his_meal_management.{xml_id}")
            self.assertEqual(plan.list_price, price, xml_id)
            self.assertEqual(plan.meal_credits, credits, xml_id)

    def test_no_package_expires(self):
        """Credits keep until they are eaten - that is the whole rule."""
        for xml_id in self.PLANS:
            plan = self.env.ref(f"his_meal_management.{xml_id}")
            self.assertEqual(plan.meal_validity_days, 0, xml_id)

    def test_a_credit_costs_the_same_in_both_tiers(self):
        """What makes one shared wallet safe: no tier is a better deal.

        If the two tiers ever priced a credit differently, a student could buy
        the cheaper one and spend it on the other pack. They do not: 500, 480
        and 450 DA per credit, weekly through semesterly, in both tiers.
        """
        for small, large in (
            ("product_plan_300_weekly", "product_plan_weekly"),
            ("product_plan_300_monthly", "product_plan_monthly"),
            ("product_plan_300_semester", "product_plan_semester"),
        ):
            small_plan = self.env.ref(f"his_meal_management.{small}")
            large_plan = self.env.ref(f"his_meal_management.{large}")
            self.assertEqual(
                small_plan.list_price / small_plan.meal_credits,
                large_plan.list_price / large_plan.meal_credits,
                f"{small} and {large} must price a credit identically",
            )

    def test_the_two_meals_cost_a_half_and_a_whole_credit(self):
        self.assertEqual(self.env.ref("his_meal_management.product_meal_300").meal_credit_cost, 0.5)
        self.assertEqual(self.env.ref("his_meal_management.product_daily_meal").meal_credit_cost, 1.0)

    def test_a_product_cannot_be_a_plan_and_a_meal_at_once(self):
        """Selling it would grant and spend in the same breath."""
        with self.assertRaises(ValidationError):
            self.env["product.product"].create(
                {
                    "name": "Impossible",
                    "type": "consu",
                    "meal_credits": 5.0,
                    "meal_credit_cost": 1.0,
                }
            )


class TestMealAllowance(TransactionCase):
    """Two meals on an empty card, and what they cost afterwards.

    The allowance is the one place the module serves a meal it has not been
    paid for, so these checks are mostly about where it STOPS: the third meal,
    the person who never subscribed, and the correction wizard — none of which
    may be allowed to run a wallet into the ground.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The advance is off by default since 2026-10-14; these tests are about
        # how it behaves when someone switches it back on.
        cls.env["ir.config_parameter"].set_param(ALLOWANCE_PARAM, "2")
        cls.person = make_person(cls.env, "Yacine")
        cls.student = cls.person.partner_id
        cls.weekly = cls.env["product.product"].create(
            {
                "name": "Weekly Meal Plan",
                "type": "service",
                "list_price": 3000.0,
                "meal_credits": 6,
                "meal_validity_days": 0,
            }
        )

    def _empty_the_card(self):
        """Buy a plan and eat all of it, which is where the allowance begins."""
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=6.0)
        self.assertEqual(self.student.meal_credits_remaining, 0)

    def test_two_meals_on_an_empty_card_and_then_it_stops(self):
        self._empty_the_card()
        self.assertEqual(self.student.meal_allowance_left, 2)

        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_left, 1)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_left, 0)
        self.assertEqual(self.student.meal_allowance_debt, 2.0)

        ledger_before = self.env["his.meal.transaction"].search_count([("partner_id", "=", self.student.id)])
        # The third is refused, and refusing it writes nothing.
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(
            self.env["his.meal.transaction"].search_count([("partner_id", "=", self.student.id)]),
            ledger_before,
        )
        # A card in debt still reads zero, never a negative balance.
        self.assertEqual(self.student.meal_credits_remaining, 0)

    def test_the_debt_is_what_the_meal_cost_not_what_a_meal_costs(self):
        """Two meals is two meals; a 300 DA one still only owes half a credit."""
        self._empty_the_card()

        self.student._consume_meal_credit(amount=0.5, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_debt, 0.5)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_debt, 1.5)
        self.assertEqual(self.student.meal_allowance_left, 0)

    def test_an_allowance_meal_is_logged_as_one(self):
        self._empty_the_card()
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)

        line = self.env["his.meal.transaction"].search(
            [("partner_id", "=", self.student.id)],
            order="id desc",
            limit=1,
        )
        self.assertEqual(line.type, "allowance")
        self.assertEqual(line.credits, -1.0)
        # No subscription behind it — that is what makes it an allowance meal.
        self.assertFalse(line.subscription_id)
        self.assertEqual(line.balance_after, 0)

    def test_a_top_up_repays_the_debt_and_rearms_the_allowance(self):
        self._empty_the_card()
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_debt, 2.0)

        sub = self.student._grant_meal_credits(self.weekly)

        # Six bought, two owed, four left to eat.
        self.assertEqual(self.student.meal_credits_remaining, 4.0)
        self.assertEqual(sub.credits_total, 6.0)
        self.assertEqual(sub.credits_used, 2.0)
        # And both allowance meals are available again.
        self.assertEqual(self.student.meal_allowance_debt, 0.0)
        self.assertEqual(self.student.meal_allowance_left, 2)

    def test_the_allowance_can_be_used_again_after_repaying(self):
        """Not a one-off tied to the first plan: every top-up re-arms it."""
        self._empty_the_card()
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=5.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_credits_remaining, 0)

        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_allowance_debt, 2.0)
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)

    def test_a_half_covered_meal_still_costs_one_allowance_meal(self):
        """One call is one meal, however many places the credits came from."""
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=5.5)
        self.assertEqual(self.student.meal_credits_remaining, 0.5)

        # A 600 DA meal against half a credit: half from the plan, half owed.
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_credits_remaining, 0)
        self.assertEqual(self.student.meal_allowance_debt, 0.5)
        self.assertEqual(self.student.meal_allowance_left, 1)

    def test_someone_who_never_bought_a_plan_has_no_allowance(self):
        """A hand-granted credit does not buy the right to run a card empty."""
        stranger = make_person(self.env, "Walk-in").partner_id
        stranger._add_meal_credits(credits=1.0, date_end=False, tx_type="adjust")
        stranger._consume_meal_credit(amount=1.0)
        self.assertEqual(stranger.meal_credits_remaining, 0)

        self.assertEqual(stranger.meal_allowance_left, 0)
        with self.assertRaises(UserError):
            stranger._consume_meal_credit(amount=1.0, allow_overdraft=True)

    def test_taking_credits_back_never_opens_an_overdraft(self):
        """The correction wizard shares this method. It must not overdraft."""
        self._empty_the_card()
        # No allow_overdraft: exactly how the wizard's negative branch calls it.
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=1.0, tx_type="adjust")
        self.assertEqual(self.student.meal_allowance_debt, 0.0)
        self.assertEqual(self.student.meal_allowance_left, 2)

    def test_the_no_negative_balance_constraint_still_holds(self):
        """The allowance must not have quietly become a negative balance."""
        self._empty_the_card()
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.student._grant_meal_credits(self.weekly)

        subs = self.env["his.meal.subscription"].search([("partner_id", "=", self.student.id)])
        for sub in subs:
            self.assertGreaterEqual(sub.credits_used, 0)
            self.assertLessEqual(sub.credits_used, sub.credits_total)
            self.assertGreaterEqual(sub.credits_remaining, 0)

    def test_the_till_is_told_the_card_is_empty(self):
        self._empty_the_card()
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)

        balance = self.student.get_meal_balance()
        self.assertEqual(balance["credits"], 0)
        self.assertEqual(balance["allowance_left"], 1)
        self.assertEqual(balance["allowance_debt"], 1.0)


@tagged("post_install", "-at_install")
class TestAtteignabilitéAuComptoir(TransactionCase):
    """Un produit correctement configure ne sert a rien s'il n'arrive pas dans la caisse.

    Le reste du fichier verifie que les credits bougent bien cote serveur, en
    appelant `_apply_meal_credits` directement. C'est necessaire mais pas
    suffisant : `test_any_till_serves_a_meal_with_nothing_configured` passait
    encore alors que la Cafétéria etait devenue incapable de servir un repas,
    parce qu'il n'assertait rien sur le CHARGEMENT des produits.

    Depuis que his_stock_mdm donne un perimetre de categories a chaque caisse,
    un produit sans pos.category -- ou dont la categorie n'est pas au perimetre
    de cette caisse -- disparait de la grille, qui est le seul endroit ou un
    repas se sert (`addProductToOrder` dans product_screen.js).

    Ces tests interrogent donc le vrai domaine de chargement d'Odoo.
    """

    def test_le_cout_en_credits_arrive_bien_dans_le_navigateur(self):
        """La grille est le SEUL chemin de service : elle doit pouvoir decider.

        `addProductToOrder` (product_screen.js) recoit un product.template, prend
        `product_variant_ids[0]` et teste `variant.meal_credit_cost > 0` pour
        savoir s'il s'agit d'un repas etudiant. Or `enhanceProductTemplate`
        (product_product.js du coeur) ne fait suivre a la fiche modele QUE les
        methodes et les getters : un champ simplement charge, lui, ne retombe
        PAS. Le cout doit donc figurer dans la liste blanche POS de
        **product.product** -- c'est ce que fait l'override de
        `product_template.py:70` (classe ProductProduct, ligne 66).

        Si cet override disparait, rien ne casse visiblement : le test
        `variant.meal_credit_cost > 0` est alors toujours faux, le tap tombe
        dans `super()` et le repas est vendu AU PRIX NORMAL sans prelever le
        moindre credit. Silencieux, et c'est de l'argent. Le bouton de service
        couvrait ce chemin auparavant ; il n'existe plus.
        """
        cfg = self.env.ref("his_stock_mdm.pos_config_cafeteria")
        champs = self.env["product.product"]._load_pos_data_fields(cfg)
        self.assertIn(
            "meal_credit_cost",
            champs,
            "le cout en credits n'est plus demande sur product.product : "
            "le tap vendra les repas au prix normal sans prelever de credit",
        )

        repas = self.env["product.product"].search([("meal_credit_cost", ">", 0)], limit=1)
        self.assertTrue(repas, "aucun repas en base : le module n'est pas charge")
        charge = repas.read(champs, load=False)[0]
        self.assertGreater(
            charge.get("meal_credit_cost") or 0,
            0,
            "le cout en credits ne survit pas au chargement POS de la variante",
        )

    def test_chaque_repas_charge_a_bien_une_variante(self):
        """`product_variant_ids?.[0]` doit exister, sinon le tap ne fait rien."""
        for xmlid in ("his_stock_mdm.pos_config_cafeteria", "his_stock_mdm.pos_config_restaurant"):
            caisse = self.env.ref(xmlid)
            repas_charges = self._chargeables(xmlid).filtered(lambda t: t.meal_credit_cost > 0)
            self.assertTrue(
                repas_charges,
                "%s ne charge aucun repas : plus aucun moyen d'en servir un" % caisse.name,
            )
            for plat in repas_charges:
                self.assertTrue(
                    plat.product_variant_ids,
                    "« %s » n'a aucune variante : product_variant_ids[0] est undefined en caisse" % plat.name,
                )

    def _chargeables(self, config_xmlid):
        config = self.env.ref(config_xmlid)
        Template = self.env["product.template"]
        return Template.search(Template._load_pos_data_domain({}, config))

    def test_les_deux_points_de_restauration_servent_les_repas(self):
        """« any food point of sale serves meals against the balance ».

        Chacun les SIENS depuis les formules (2026-10-15) : les packs a la
        Cafeteria, la formule Restaurant au Restaurant.
        """
        ref = self.env.ref
        for config_xmlid, formules in (
            ("his_stock_mdm.pos_config_cafeteria", ("product_pack_300", "product_pack_600")),
            ("his_stock_mdm.pos_config_restaurant", ("product_formule_restaurant",)),
        ):
            chargeables = self._chargeables(config_xmlid)
            for xmlid in formules:
                plat = ref(f"his_meal_management.{xmlid}")
                self.assertIn(
                    plat,
                    chargeables,
                    "%s ne charge pas « %s » : son bouton de service sera vide" % (ref(config_xmlid).name, plat.name),
                )

    def test_les_packs_se_vendent_au_copy_center(self):
        """« the IT centre sells the plans »."""
        packs = self.env["product.template"].search([("meal_credits", ">", 0)])
        self.assertTrue(packs, "aucun forfait en base : le module n'est pas charge")
        chargeables = self._chargeables("his_stock_mdm.pos_config_copy_center")
        for pack in packs:
            self.assertIn(
                pack,
                chargeables,
                "le Copy Center ne peut pas vendre « %s »" % pack.name,
            )

    def test_rien_de_comestible_au_copy_center(self):
        """Regle metier : le Copy Center ne vend que des articles d'etude."""
        chargeables = self._chargeables("his_stock_mdm.pos_config_copy_center")
        comestibles = chargeables.filtered(lambda p: p.meal_credit_cost > 0)
        self.assertFalse(
            comestibles,
            "le Copy Center propose des repas : %s" % comestibles.mapped("name"),
        )


@tagged("post_install", "-at_install")
class TestMealPrivacy(TransactionCase):
    """Audit S-6, the meal half: what a till may learn about a student."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.student = make_person(cls.env, "Samia").partner_id
        cls.other = make_person(cls.env, "Karim").partner_id
        plan = cls.env["product.product"].create({"name": "Plan S6", "type": "service", "meal_credits": 6})
        cls.student._grant_meal_credits(plan)
        cls.other._grant_meal_credits(plan)

        def user(login, *xmlids):
            return cls.env["res.users"].create(
                {
                    "name": login,
                    "login": login,
                    "group_ids": [Command.set([cls.env.ref(x).id for x in ("base.group_user", *xmlids)])],
                }
            )

        cls.staff = user("sans.role.meal")
        cls.cashier = user("caissier.meal.s6", "his_meal_management.group_meal_cashier")
        cls.officer = user("officier.meal.s6", "his_meal_management.group_meal_officer")

    def test_the_balance_is_for_tills_only(self):
        """Probe P7: any employee got the matricule, plan and balance back."""
        with self.assertRaises(AccessError):
            self.student.with_user(self.staff).get_meal_balance()
        balance = self.student.with_user(self.cashier).get_meal_balance()
        self.assertEqual(balance["credits"], 6)

    def test_a_cashier_still_finds_the_student(self):
        self.assertEqual(self.student.with_user(self.cashier).read(["name"])[0]["name"], "Samia")

    def test_an_officer_issues_a_card(self):
        """Recette 2026-10-17 (P-03) : l'officier emet les cartes (README 10),
        mais le miroir vers res.partner.barcode s'ecrivait avec ses droits."""
        self.env.invalidate_all()
        card = (
            self.env["his.meal.card"]
            .with_user(self.officer)
            .create({"partner_id": self.other.id, "code": "0099000777"})
        )
        self.assertEqual(card.state, "active")
        self.assertEqual(self.other.barcode, "0099000777")

    def test_a_cashier_reads_only_the_ledger_lines_they_wrote(self):
        """Probe P3: a cashier read every student's meal history."""
        self.student.with_user(self.cashier).sudo()._consume_meal_credit()
        Ledger = self.env["his.meal.transaction"]
        seen = Ledger.with_user(self.cashier).search([])
        self.assertTrue(seen)
        self.assertEqual(seen.user_id, self.cashier)
        self.assertEqual(
            Ledger.with_user(self.officer).search_count([("partner_id", "in", (self.student | self.other).ids)]),
            3,
            "the officer still reads the whole ledger",
        )


@tagged("post_install", "-at_install")
class TestNoAdvanceByDefault(TransactionCase):
    """Since 2026-10-14 a subscriber with an empty card is refused like anyone else.

    The advance machinery stays, behind a system parameter that defaults to 0:
    a debt run up while it was on must still be repaid at the next top-up.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].search([("key", "=", ALLOWANCE_PARAM)]).unlink()
        cls.student = make_person(cls.env, "Amine").partner_id
        cls.weekly = cls.env["product.product"].create(
            {
                "name": "Weekly Meal Plan",
                "type": "service",
                "list_price": 3000.0,
                "meal_credits": 6,
                "meal_validity_days": 0,
            }
        )

    def test_an_empty_card_is_refused_even_for_a_subscriber(self):
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=6.0)

        self.assertEqual(self.student.meal_allowance_left, 0)
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertFalse(
            self.env["his.meal.transaction"].search([("partner_id", "=", self.student.id), ("type", "=", "allowance")])
        )
        balance = self.student.get_meal_balance()
        self.assertEqual(balance["allowance_left"], 0)
        self.assertEqual(balance["allowance_total"], 0)

    def test_half_a_credit_does_not_buy_a_full_meal(self):
        """Without the advance, the half the plan cannot cover is not owed: it is refused."""
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=5.5)
        with self.assertRaises(UserError):
            self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        self.assertEqual(self.student.meal_credits_remaining, 0.5)

    def test_a_debt_from_before_is_still_repaid(self):
        params = self.env["ir.config_parameter"]
        params.set_param(ALLOWANCE_PARAM, "2")
        self.student._grant_meal_credits(self.weekly)
        self.student._consume_meal_credit(amount=6.0)
        self.student._consume_meal_credit(amount=1.0, allow_overdraft=True)
        params.set_param(ALLOWANCE_PARAM, "0")

        self.assertEqual(self.student.meal_allowance_debt, 1.0)
        self.student._grant_meal_credits(self.weekly)
        self.assertEqual(self.student.meal_allowance_debt, 0.0)
        self.assertEqual(self.student.meal_credits_remaining, 5.0)
