/* Copyright 2026 Abdo Chabouti
 * License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl). */

import {AppsMenu} from "@web_responsive/components/apps_menu/apps_menu.esm";
import {AppsMenuCanonicalSearchBar} from "@web_responsive/components/menu_canonical_searchbar/searchbar.esm";
import {browser} from "@web/core/browser/browser";
import {patch} from "@web/core/utils/patch";
import {router} from "@web/core/browser/router";
import {user} from "@web/core/user";
import {useExternalListener} from "@odoo/owl";
import {useHotkey} from "@web/core/hotkeys/hotkey_hook";
import {useService} from "@web/core/utils/hooks";

// Supprime le clignotement de la grille d'applications entre deux ecrans.
//
// web_responsive ouvre le tiroir des que l'URL ne porte pas encore de menu_id :
//
//     const menuId = Number(this.router.current.menu_id || 0);
//     this.state = useState({open: menuId === 0});
//
// C'est juste au premier chargement — on arrive bien sur la grille — mais faux
// partout ailleurs. En revenant du point de vente vers le back-office, l'URL
// porte une action et pas encore de menu_id : la grille s'ouvre, l'action finit
// de charger, ACTION_MANAGER:UI-UPDATED la referme. D'ou l'eclair d'un dixieme
// de seconde entre les deux ecrans.
//
// L'atterrissage legitime ne passe pas par la : WebClient._loadDefaultApp, que
// web_responsive patche aussi, ouvre le tiroir quand Odoo n'a aucune action a
// charger. C'est le bon signal, et il reste intact.
//
// Correctif dans un module a nous, jamais dans la copie de l'OCA : voir
// web_responsive/VENDOR.md.
patch(AppsMenu.prototype, {
    setup() {
        super.setup();
        this.hisAction = useService("action");
        this.hisBehind = null;
        // Precedent / Suivant du navigateur. Ecoute directe : le routeur d'Odoo ignore un popstate
        // dont l'entree n'a pas d'etat, et n'ouvre jamais la grille (web_responsive ne pose que la
        // classe du body). L'etat de l'ecran affiche est celui que le service d'actions garde sur son
        // controleur (controller.state) : le routeur, lui, a deja pris celui de l'entree.
        useExternalListener(window, "popstate", () => {
            const controller = this.hisAction.currentController;
            const current = router.current || {};
            if (this.state.open && this.hisBehind) {
                // depuis la grille : l'entree d'avant est l'ecran du dessous ; le routeur vient d'y
                // recopier l'etat vide de la grille, on remet le bon
                router.replaceState(this.hisBehind.state, {replace: true});
                this.hisBehind = null;
                this.setOpenState(false);
            } else if (!this.state.open && controller && !current.action && !current.actionStack?.length) {
                // vers une entree /odoo (une grille d'avant) : on la rouvre ; l'icone rendra l'ecran affiche
                this.hisBehind = {jsId: controller.jsId, state: controller.state || {}};
                super.setOpenState(true);
            }
        });

        if (!user.context.is_redirect_to_home || !this.state.open) {
            return;
        }

        // Une URL qui demande quelque chose de precis n'est pas un
        // atterrissage. On ferme avant le premier rendu, donc rien ne clignote.
        const current = router.current || {};
        if (current.action || current.actionStack?.length || current.resId) {
            this.state.open = false;
        }
    },

    // La grille est une page a part entiere (remarques du 2026-12-21).
    // - Un clic sur l'icone sur la grille d'atterrissage : rien derriere, donc la fermer montrait
    //   une page blanche. Elle reste ouverte.
    // - Ouverte par-dessus une application, l'URL passe a /odoo : actualiser montre la grille et
    //   le bouton Precedent revient a l'application. Refermee sans choisir d'application, l'URL de
    //   l'ecran du dessous revient ; une application choisie pose sa propre URL.
    // Echap ne fait rien sur la grille, ouverte a l'atterrissage ou par-dessus une application
    // (remarque du 2026-12-21) : on en sort en choisissant une application, par Precedent, ou par
    // l'icone. web_responsive y branchait la fermeture : on garde seulement ses fleches.
    _setupKeyNavigation() {
        const repeatable = {allowRepeat: true};
        for (const [key, direction] of [
            ["ArrowRight", "next"],
            ["ArrowLeft", "prev"],
            ["ArrowDown", "next"],
            ["ArrowUp", "prev"],
        ]) {
            useHotkey(key, () => this._onWindowKeydown(direction), repeatable);
        }
    },

    // web_responsive efface l'etat de l'entree courante a chaque clic sur l'icone
    // (history.replaceState(null, ...) : son test `href.includes(hash)` est toujours vrai). Sans
    // etat, le routeur d'Odoo ignore ensuite le Precedent vers cette entree : l'URL change, pas
    // l'ecran. On remet l'etat ; l'URL qu'il a posee reste.
    onMenuClick() {
        const kept = browser.history.state;
        super.onMenuClick();
        if (kept && !browser.history.state) {
            browser.history.replaceState(kept, "", browser.location.href);
        }
    },

    setOpenState(open) {
        const controller = this.hisAction.currentController;
        if (!open && !controller) {
            return;
        }
        if (open && !this.state.open && controller) {
            this.hisBehind = {jsId: controller.jsId, state: controller.state || {...router.current}};
            router.pushState({}, {replace: true});
        } else if (!open && this.state.open && this.hisBehind) {
            if (this.hisBehind.jsId === controller.jsId) {
                router.replaceState(this.hisBehind.state, {replace: true});
            }
            this.hisBehind = null;
        }
        super.setOpenState(open);
    },
});

// La recherche de la grille a le focus et fermait aussi la grille sur Echap quand elle est vide.
// Echap y efface encore le texte tape ; vide, il ne fait rien. Les variantes Fuse et Odoo heritent.
patch(AppsMenuCanonicalSearchBar.prototype, {
    _onKeyDown(ev) {
        if (ev.code === "Escape" && !this.inputValue) {
            ev.stopPropagation();
            ev.preventDefault();
            return;
        }
        return super._onKeyDown(ev);
    },
});
