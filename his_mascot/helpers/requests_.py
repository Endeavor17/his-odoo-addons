# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tools.misc import format_date

from .base import Helper, action_url, card, line, state_label
from .space import my_space, space_link

MAX_LINES = 8
SPACE = ("his.hr.space", "hr.leave", "his.hr.training.need", "his.hr.mobility.request")
PURCHASE = "his.purchase.request"
TICKET = "helpdesk.ticket"


def _span(env, start, end):
    start, end = format_date(env, start), format_date(env, end)
    return start if start == end else f"{start} – {end}"


class MyRequests(Helper):
    name = "my_requests"
    description = (
        "Show the status of the user's own open requests: leave, training needs, mobility, purchase "
        "requests and helpdesk tickets."
    )
    models = (*SPACE, PURCHASE, "helpdesk.ticket.stage", TICKET)

    def _parts(self, env):
        readable = {m for m in self.models if m in env and env[m].has_access("read")}
        return (
            set(SPACE) <= readable and bool(env.user.employee_id),
            PURCHASE in readable,
            TICKET in readable,
        )

    def available(self, env):
        return any(self._parts(env))

    def run(self, env):
        space_ok, purchase_ok, ticket_ok = self._parts(env)
        lines = []
        if space_ok:
            space = my_space(env)
            for leave in space.leave_ids:
                # jamais le type : un arret maladie ou une visite medicale reste un « conge »
                span = _span(env, leave.request_date_from, leave.request_date_to)
                lines.append(line(env._("Leave"), f"{span} · {state_label(leave)}"))
            for need in space.need_ids:
                # l'intitule d'un besoin est du texte libre : la date seulement
                lines.append(
                    line(env._("Training need"), f"{format_date(env, need.create_date)} · {state_label(need)}")
                )
            for mobility in space.mobility_ids:
                when = mobility.wished_date or mobility.create_date
                lines.append(line(env._("Mobility"), f"{format_date(env, when)} · {state_label(mobility)}"))
        if purchase_ok:
            for request in env[PURCHASE].search(
                [("requester_user_id", "=", env.uid), ("state", "not in", ("done", "cancel"))], limit=MAX_LINES
            ):
                url = action_url(env, "his_purchase.action_my_requests", request.id)
                lines.append(line(request.name, state_label(request), url))
        if ticket_ok:
            for ticket in env[TICKET].search(
                [("partner_id", "=", env.user.partner_id.id), ("stage_id.closed", "=", False)], limit=MAX_LINES
            ):
                lines.append(line(ticket.number, ticket.stage_id.name or "", f"/my/ticket/{ticket.id}"))
        title = env._("My requests") if lines else env._("You have no open request.")
        return card(title, lines[:MAX_LINES], space_link(env) if space_ok else False)
