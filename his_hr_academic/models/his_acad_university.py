from odoo import fields, models


class HisAcadUniversity(models.Model):
    """A teacher's home university or research institution (list of the academics' form)."""

    _name = "his.acad.university"
    _description = "Home University"
    _order = "sequence, name"

    # Noms propres tels que publies (arabe) : pas de traduction.
    name = fields.Char(required=True)
    sequence = fields.Integer()
    active = fields.Boolean(default=True)


class HisAcadDigitalTool(models.Model):
    """A digital teaching tool an applicant has used (Campus+ questions)."""

    _name = "his.acad.digital.tool"
    _description = "Digital Teaching Tool"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer()
