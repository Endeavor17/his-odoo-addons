import { Component, onWillUnmount, useEffect, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { localization } from "@web/core/l10n/localization";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ChatPanel } from "../chat/chat_panel";
import { Greeting } from "../tour/greeting";
import { MascotRing } from "./ring";

export class Mascot extends Component {
    static template = "his_mascot.Mascot";
    static components = { ChatPanel, Greeting, MascotRing };
    static props = {};

    setup() {
        this.mascot = useService("his_mascot");
        this.state = useState(this.mascot.state);
        this.ui = useState(useService("ui"));
        useEffect(
            (on, two) => {
                // Odoo's chat bubbles share this corner: lift them above us while we are shown.
                // In RTL we sit on the left and the bubbles stay on the right: nothing to lift.
                const lift = on && localization.direction !== "rtl";
                document.body.classList.toggle("o_his_mascot_on", lift);
                document.body.classList.toggle("o_his_mascot_two", lift && two);
            },
            () => [this.state.enabled && this.state.display === "shown", this.state.hasGuide]
        );
        onWillUnmount(() => document.body.classList.remove("o_his_mascot_on", "o_his_mascot_two"));
    }

    get showGreeting() {
        const s = this.state;
        return !s.onboardingDone && !s.greetingDismissed && !s.panelOpen && !s.touring;
    }

    get size() {
        return this.ui.isSmall ? 48 : 56;
    }

    get labels() {
        return {
            open: _t("Open the chat with Oblivious"),
            close: _t("Close the chat"),
            guide: _t("Open the guide"),
            restore: _t("Show Oblivious"),
        };
    }

    onClickMascot() {
        this.mascot.togglePanel();
    }

    onClickGuide() {
        this.mascot.openGuide();
    }

    restore() {
        this.mascot.setDisplay("shown");
    }
}

registry.category("main_components").add("his_mascot.Mascot", { Component: Mascot });
