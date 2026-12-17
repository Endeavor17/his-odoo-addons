# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le portail ferme ses propres tickets, et seulement par le formulaire."""

from odoo import http
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestFermeturePortail(HttpCase):
    def test_un_compte_ne_ferme_que_ses_tickets(self):
        for login in ("zz_portail_a", "zz_portail_b"):
            new_test_user(self.env, login=login, password=login + "!pw", groups="base.group_portal")
        owner = self.env["res.users"].search([("login", "=", "zz_portail_a")])
        ticket = self.env["helpdesk.ticket"].create(
            {"name": "Ticket de A", "description": "<p>x</p>", "partner_id": owner.partner_id.id}
        )
        done = self.env["helpdesk.ticket.stage"].search([("close_from_portal", "=", True)], limit=1)
        self.assertTrue(done)
        self.authenticate("zz_portail_b", "zz_portail_b!pw")
        resp = self.url_open(
            "/ticket/close",
            data={"csrf_token": http.Request.csrf_token(self), "ticket_id": ticket.id, "stage_id": done.id},
            allow_redirects=False,
        )
        self.assertTrue(resp.headers.get("Location", "").endswith("/my"))
        resp = self.url_open(f"/ticket/close?ticket_id={ticket.id}&stage_id={done.id}", allow_redirects=False)
        ticket.invalidate_recordset()
        self.assertNotEqual(ticket.stage_id, done)
