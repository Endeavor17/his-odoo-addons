import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";

// Audit UX RH, bug 5 : le client web enregistre un formulaire ouvert quand la page se
// ferme, y compris la fenetre « Nouveau conge » ; une demande partait alors chez le
// responsable sans clic sur « Soumettre ». Une demande de conge NOUVELLE n'est jamais
// enregistree en quittant la page : le navigateur demande confirmation si elle a ete
// commencee, sinon elle est abandonnee. Quitter par le fil d'Ariane ou un menu demande
// d'abandonner la demande ou de rester. Les autres formulaires ne changent pas.
patch(FormController.prototype, {
    _hisIsNewLeave() {
        return this.props.resModel === "hr.leave" && this.model.root.isNew;
    },

    async beforeUnload(ev) {
        if (this._hisIsNewLeave()) {
            if (this.model.root.dirty) {
                ev.preventDefault();
                ev.returnValue = "Unsaved changes";
            }
            return;
        }
        return super.beforeUnload(ev);
    },

    async beforeLeave(options = {}) {
        if (this._hisIsNewLeave() && this.model.root.dirty && !options.forceLeave) {
            const leave = await new Promise((resolve) => {
                this.dialogService.add(
                    ConfirmationDialog,
                    {
                        body: _t("This time off request has not been submitted. Leave and discard it?"),
                        confirmLabel: _t("Discard"),
                        confirm: () => resolve(true),
                        cancel: () => resolve(false),
                    },
                    { onClose: () => resolve(false) }
                );
            });
            if (leave) {
                await this.model.root.discard();
            }
            return leave;
        }
        return super.beforeLeave(options);
    },

    beforeVisibilityChange() {
        if (this._hisIsNewLeave()) {
            return;
        }
        return super.beforeVisibilityChange();
    },
});
