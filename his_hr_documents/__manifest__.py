# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HR Administrative Documents - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "HR's own forms as editable templates: company letterheads, document identity, register numbers",
    "description": """
Spec : docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md (section 9 overrides).
Plan : docs/superpowers/plans/2026-12-21-hr-admin-documents-pr1.md.

PR 1 : identite des societes pour les documents (code HIS / HTC / IRA, raison sociale, adresse,
numero employeur), papier a en-tete par societe pose a l'impression des modeles LibreOffice,
registre N° 0001/RH/<CODE>/<ANNEE> sans trou, ecran des modeles des documents RH.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_leave", "his_hr_time", "his_hr_lifecycle", "his_report_templates", "his_partner_dz"],
    "data": [
        "security/ir.model.access.csv",
        "views/res_company_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
