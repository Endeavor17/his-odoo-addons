# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tools.misc import format_date, formatLang

from .base import Helper, action_url, card, line

SPACE_ACTION = "his_hr_space.action_server_his_space"
TODO_ACTION = "his_hr_space.action_his_todo"
MAX_TODOS = 5


def space_link(env):
    url = action_url(env, SPACE_ACTION)
    return {"url": url, "label": env._("Open My Space")} if url else False


def my_space(env):
    """Mon espace, calcule pour la personne connectee, avec ses droits : comme quand elle l'ouvre."""
    return env["his.hr.space"].create({})


class MyLeave(Helper):
    name = "my_leave"
    description = "Show the user's own annual leave: days available, days allocated, requests pending."
    models = ("his.hr.space", "hr.leave")
    needs_employee = True

    def run(self, env):
        space = my_space(env)
        return card(
            env._("My leave"),
            [
                # le solde est celui du conge annuel seulement, comme Mon espace
                line(
                    env._("Annual leave available"), env._("%s days", formatLang(env, space.annual_available, digits=1))
                ),
                line(
                    env._("Annual leave allocated"), env._("%s days", formatLang(env, space.annual_allocated, digits=1))
                ),
                line(env._("Requests pending"), str(space.pending_count)),
            ],
            space_link(env),
        )


class MyTodo(Helper):
    name = "my_todo"
    description = "Show the user's own HR to-dos (tasks waiting for them) and an open questionnaire."
    models = ("his.hr.space", "mail.activity")
    needs_employee = True

    def run(self, env):
        space = my_space(env)
        lines = [line(env._("To do"), str(space.todo_count))]
        if space.qvp_label:
            lines.append(line(space.qvp_label))
        for activity in space.activity_ids[:MAX_TODOS]:
            # le genre et l'echeance seulement : jamais le resume ni le nom du dossier, qui peut nommer un collegue
            lines.append(line(activity.his_hr_kind or "", format_date(env, activity.date_deadline)))
        url = action_url(env, TODO_ACTION)
        return card(env._("My to-dos"), lines, {"url": url, "label": env._("Open my to-dos")} if url else False)


class MySpace(Helper):
    name = "open_my_space"
    description = "Give the link to My Space, where the user sees their leave, to-dos and requests."
    models = ("his.hr.space",)

    def run(self, env):
        return card(env._("My Space"), [], space_link(env))
