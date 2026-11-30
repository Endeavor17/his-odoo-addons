from odoo import fields, models


class HisHrApiRequest(models.Model):
    """Une trace par appel du point d'entree public, ecrite AVANT la
    validation : le comptage par adresse et par email voit aussi les appels
    rejetes. Purgee apres 30 jours par le passage quotidien."""

    _name = "his.hr.api.request"
    _description = "Recruitment API Call"
    _order = "id desc"

    ip = fields.Char(index=True)
    email = fields.Char(index=True)
    outcome = fields.Char()
    applicant_id = fields.Many2one("hr.applicant", ondelete="set null")
