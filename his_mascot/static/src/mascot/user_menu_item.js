import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

// Always reachable, also from the phone's burger menu: the way back after hiding her.
function mascotItem(env) {
    const mascot = env.services.his_mascot;
    const hidden = mascot.state.display === "hidden";
    return {
        type: "item",
        id: "his_mascot",
        description: hidden ? _t("Show Oblivious") : _t("Hide Oblivious"),
        callback: () => mascot.setDisplay(hidden ? "shown" : "hidden"),
        show: () => mascot.state.enabled,
        sequence: 45,
    };
}

registry.category("user_menuitems").add("his_mascot", mascotItem);
