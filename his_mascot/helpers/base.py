# Part of Odoo. See LICENSE file for full copyright and licensing details.

NO_ARGUMENTS = {"type": "object", "properties": {}, "additionalProperties": False}


class Helper:
    name = ""
    description = ""  # anglais, envoye au modele
    parameters = NO_ARGUMENTS
    models = ()  # tous les modeles lus : le test des domaines exclus s'y fie
    needs_employee = False

    def available(self, env):
        """Proposee seulement si la personne peut deja lire ce que l'aide lit."""
        if self.needs_employee and not env.user.employee_id:
            return False
        return all(model in env and env[model].has_access("read") for model in self.models)

    def run(self, env, **arguments):
        raise NotImplementedError


def line(label, value="", url=False):
    return {"label": label, "value": value, "url": url}


def card(title, lines=(), link=False):
    return {"kind": "card", "title": title, "lines": list(lines), "link": link}


def action_url(env, xmlid, res_id=None):
    action = env.ref(xmlid, raise_if_not_found=False)
    if not action:
        return False
    return f"/odoo/action-{action.id}" + (f"/{res_id}" if res_id else "")


def state_label(record, field="state"):
    return dict(record._fields[field]._description_selection(record.env)).get(record[field], "")
