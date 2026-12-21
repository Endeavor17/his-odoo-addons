# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HR Administrative Documents - Groupe HIS-HTC-IRA",
    "version": "19.0.1.2.0",
    "category": "Human Resources",
    "summary": "HR's own forms as editable templates: company letterheads, document identity, register numbers",
    "description": """
Spec : docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md (section 9 overrides).
Plans : docs/superpowers/plans/2026-12-21-hr-admin-documents-pr1.md, -pr2.md, -pr3.md.

PR 1 : identite des societes pour les documents (code HIS / HTC / IRA, raison sociale, adresse,
numero employeur), papier a en-tete par societe pose a l'impression des modeles LibreOffice,
registre N° 0001/RH/<CODE>/<ANNEE> sans trou, ecran des modeles des documents RH.

PR 2 : permission de sortie (type de conge en heures, D3), ordre de mission (his.hr.mission, absence Mission,
D6), attestation de travail sur demande (his.hr.work.attestation, D5).

PR 3 : les autres formulaires de la RH : demandes de conge et de recuperation (D1, D2), autorisations de sortie a la
validation (D7, D8), certificat de travail remis en main propre (D4), formulaire de restitution (D9), demande
d'heures supplementaires (D10), contrat de travail (D11).
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_leave", "his_hr_time", "his_hr_lifecycle", "his_report_templates", "his_partner_dz"],
    "data": [
        "security/ir.model.access.csv",
        "security/his_hr_documents_security.xml",
        "report/hr_document_reports.xml",
        "data/hr_documents_data.xml",
        "views/res_company_views.xml",
        "views/hr_leave_views.xml",
        "views/his_hr_mission_views.xml",
        "views/his_hr_work_attestation_views.xml",
        "views/menus.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
