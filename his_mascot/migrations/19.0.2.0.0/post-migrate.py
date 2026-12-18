# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""V3 : deux textes de la V1 deviennent faux (elle voit maintenant les donnees de la personne, et Mon espace
n'affiche pas de bulletins). Les enregistrements sont en noupdate : on les reecrit ici, seulement si l'admin
ne les a pas modifies. Traductions recopiees de i18n/fr.po et i18n/ar.po."""

from odoo import SUPERUSER_ID, api

REWRITES = [
    (
        "his_mascot.answer_who",
        "answer",
        "I am Zellij, the welcome guide of the HIS portal. I can show you around and open the guide. "
        "I cannot see any of your data.",
        "I am Zellij, the welcome guide of the HIS portal. I can show you your own leave, requests and to-dos, "
        "and only what you can already open.",
        {
            "fr": "Je suis Zellij, la guide d'accueil du portail HIS. Je peux te montrer tes propres congés, "
            "demandes et tâches, et seulement ce que tu peux déjà ouvrir.",
            "ar": "أنا زليج، مرشدة الترحيب في بوابة HIS. يمكنني أن أريك إجازاتك وطلباتك ومهامك أنت، "
            "ولا شيء غير ما يمكنك فتحه أصلًا.",
        },
    ),
    (
        "his_mascot.step_my_space",
        "body",
        "Your own corner: leave, payslips, documents and requests.",
        "Your own corner: leave, to-dos and requests.",
        {
            "fr": "Ton espace à toi : congés, tâches et demandes.",
            "ar": "ركنك الخاص: الإجازات والمهام والطلبات.",
        },
    ),
]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    langs = [code for code, _name in env["res.lang"].get_installed() if code != "en_US"]
    for xmlid, field, old, new, translated in REWRITES:
        record = env.ref(xmlid, raise_if_not_found=False)
        if not record or record.with_context(lang="en_US")[field] != old:
            continue
        record.with_context(lang="en_US")[field] = new
        values = {code: translated[code[:2]] for code in langs if code[:2] in translated}
        if values:
            record.update_field_translations(field, values)
