# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Document Templates (LibreOffice) - Groupe HIS-HTC-IRA",
    "version": "19.0.1.1.0",
    "category": "Productivity",
    "summary": "Printed documents filled from LibreOffice templates: template screen, trusted designers, upload checks",
    "description": """
Spec : docs/superpowers/specs/2026-12-11-hr-academic-design.md, section 11.
Plan : docs/superpowers/plans/2026-12-11-hr-academic.md, PR 3.

Ecran « Document Templates » sur les rapports report_py3o : telecharger le modele
courant, en envoyer un nouveau, revenir au modele livre, qui et quand. Un modele
execute du Python non sandboxe : seul le groupe de confiance « Template Designer »
envoie ou retire un modele, et seulement par l'assistant d'envoi.

Edition dans le navigateur (Collabora CODE, spec 2026-12-15-template-editor) :
l'editeur n'ecrit qu'un brouillon, que l'assistant controle et applique.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["report_py3o", "his_access_base", "his_hr_base"],
    "data": [
        "security/his_report_templates_security.xml",
        "security/ir.model.access.csv",
        "report/template_check.xml",
        "views/his_template_upload_views.xml",
        "views/his_template_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["his_report_templates/static/src/editor/*"],
    },
    "installable": True,
}
