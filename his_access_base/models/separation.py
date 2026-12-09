# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Deux roles qu'une meme personne ne doit pas cumuler.

Lu par le test de politique d'acces (sur la base) et par l'interim (a
l'activation : un remplacement ne cree pas le cumul que le poste interdit).
"""

SEPARATION_DES_TACHES = [
    (
        "his_admission.group_his_finance",
        "his_crm_pipeline.group_admissions_conseiller",
        "Qui encaisse ne doit pas etre celui qui a vendu : l'encaissement fait basculer le lead en gagne.",
    ),
]
