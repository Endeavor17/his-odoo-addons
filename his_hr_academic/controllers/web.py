from odoo import http
from odoo.addons.portal.controllers.web import Home
from odoo.http import request


class HisTeacherHome(Home):
    def _login_redirect(self, uid, redirect=None):
        url = super()._login_redirect(uid, redirect=redirect)
        # Un enseignant (compte portail) arrive sur son espace, pas sur la page compte d'Odoo
        # (factures, adresses...) : la page compte reste accessible par le fil d'Ariane.
        # Venu de /my sans etre connecte, Odoo demande « /my? », point d'interrogation compris.
        if url.partition("?")[0].rstrip("/") in ("/my", "/my/home") and self._his_is_teacher(uid):
            return "/my/teaching"
        return url

    @http.route()
    def web_login(self, redirect=None, **kw):
        # Deja connecte, un enseignant qui retouche le lien de son message va droit a son espace. Le lien
        # d'un autre (ordinateur partage) montre le formulaire, meme avec une destination.
        if request.httprequest.method == "GET" and self._his_is_teacher(request.env.uid):
            if (kw.get("login") or "").strip().lower() in ("", request.env.user.login.lower()):
                return request.redirect(self._login_redirect(request.env.uid, redirect=redirect))
            redirect = None
            request.params.pop("redirect", None)  # auth_signup le relit la
        return super().web_login(redirect=redirect, **kw)

    @staticmethod
    def _his_is_teacher(uid):
        user = request.env["res.users"].sudo().browse(uid)
        if not user.share:
            return False
        # Les etudiants ont aussi une fiche personne : seuls les enseignants vont a leur espace.
        domain = [("partner_id", "=", user.partner_id.id), ("type_personne", "=", "enseignant")]
        return bool(request.env["his.person"].sudo().search_count(domain))
