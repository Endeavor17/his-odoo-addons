import logging

from odoo import SUPERUSER_ID, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Missions confirmed before this version: the amount already in their pay line, else today's grid."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Rate = env["his.acad.mission.rate"]
    for mission in env["his.acad.mission"].search([("state", "=", "confirmed"), ("confirmed_amount", "=", 0)]):
        line = env["his.acad.pay.line"].search([("mission_id", "=", mission.id)], order="id desc", limit=1)
        if line:
            mission.confirmed_amount = line.amount
            continue
        try:
            mission.confirmed_amount = Rate._his_amount(mission.kind, mission.domain_group, mission.count)
        except UserError as error:  # a grid row removed since: seen on the mission, never stops the upgrade
            _logger.warning("Mission %s keeps no confirmed amount: %s", mission.id, error)
