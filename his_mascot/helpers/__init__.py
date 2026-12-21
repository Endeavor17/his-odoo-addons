# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Les aides de Oblivious : le modele en choisit une, notre code la lance avec les droits de la personne.

Une aide ne prend jamais une personne ni un identifiant d'enregistrement ; sa carte ne porte que des
libelles, des etats, des dates et des liens construits ici.
"""

from .menus import FindMenu
from .requests_ import MyRequests
from .space import MyLeave, MySpace, MyTodo

HELPERS = {helper.name: helper for helper in (FindMenu(), MyLeave(), MyTodo(), MyRequests(), MySpace())}

# Prefixes des modeles qu'aucune aide ne lit (paie, visites medicales, dossier RH, comptabilite, messages).
EXCLUDED = (
    "his.hr.pay.",
    "his.hr.medical.visit",
    "his.hr.document",
    "his.acad.pay",
    "account.",
    "mail.message",
    "hr.employee",
)
