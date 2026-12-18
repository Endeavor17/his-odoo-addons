# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

KEEP_DAYS = 90


class HisMascotUsage(models.Model):
    """Combien de messages une personne a envoyes au modele, par heure. Aucun contenu."""

    _name = "his.mascot.usage"
    _description = "Mascot model usage"
    _order = "bucket desc"

    user_id = fields.Many2one("res.users", required=True, ondelete="cascade", index=True)
    bucket = fields.Datetime("Hour", required=True, help="Start of the hour, UTC.")
    count = fields.Integer(required=True, default=0)

    _user_bucket_unique = models.Constraint("UNIQUE(user_id, bucket)", "One counter per person and hour.")

    @api.model
    def _reserve(self, hourly, daily):
        """Reserve une place AVANT l'appel, dans sa propre transaction validee tout de suite : un message
        qui part compte meme si la requete echoue ensuite, et deux workers ne depassent pas la limite."""
        with self.env.registry.cursor() as cr:
            cr.execute(
                "SELECT COALESCE(SUM(count), 0) FROM his_mascot_usage"
                " WHERE bucket >= date_trunc('day', now() AT TIME ZONE 'UTC')"
            )
            if cr.fetchone()[0] >= daily:
                return False
            cr.execute(
                """INSERT INTO his_mascot_usage (user_id, bucket, count, create_uid, write_uid, create_date, write_date)
                   VALUES (%(uid)s, date_trunc('hour', now() AT TIME ZONE 'UTC'), 1, %(uid)s, %(uid)s,
                           now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC')
                   ON CONFLICT (user_id, bucket) DO UPDATE
                       SET count = his_mascot_usage.count + 1, write_date = EXCLUDED.write_date
                       WHERE his_mascot_usage.count < %(hourly)s
                   RETURNING id""",
                {"uid": self.env.uid, "hourly": hourly},
            )
            return bool(cr.fetchone())

    @api.model
    def _count_helper(self, helper):
        """Quelle aide sert, par jour : ni la personne ni le message."""
        with self.env.registry.cursor() as cr:
            cr.execute(
                # ni create_uid ni write_uid : le compteur ne nomme personne
                """INSERT INTO his_mascot_helper_count (helper, day, count, create_date, write_date)
                   VALUES (%(helper)s, (now() AT TIME ZONE 'UTC')::date, 1,
                           now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC')
                   ON CONFLICT (helper, day) DO UPDATE SET count = his_mascot_helper_count.count + 1""",
                {"helper": helper},
            )

    @api.autovacuum
    def _gc_his_mascot_usage(self):
        limit = fields.Datetime.subtract(fields.Datetime.now(), days=KEEP_DAYS)
        self.sudo().search([("bucket", "<", limit)]).unlink()
        self.env["his.mascot.helper.count"].sudo().search([("day", "<", limit.date())]).unlink()


class HisMascotHelperCount(models.Model):
    _name = "his.mascot.helper.count"
    _description = "Mascot helper use per day"
    _order = "day desc, helper"

    helper = fields.Char(required=True)
    day = fields.Date(required=True)
    count = fields.Integer(required=True, default=0)

    _helper_day_unique = models.Constraint("UNIQUE(helper, day)", "One counter per helper and day.")
