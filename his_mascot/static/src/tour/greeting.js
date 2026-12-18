import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { MascotRing } from "../mascot/ring";

export const DISMISS_KEY = "his_mascot.greeting_dismissed";

export class Greeting extends Component {
    static template = "his_mascot.Greeting";
    static components = { MascotRing };
    static props = {};

    setup() {
        this.mascot = useService("his_mascot");
        this.state = useState(this.mascot.state);
        onMounted(() => this.mascot.setMood("waving"));
        onWillUnmount(() => {
            if (this.state.mood === "waving") {
                this.mascot.setMood("idle");
            }
        });
    }

    get labels() {
        return {
            title: _t("Welcome to the HIS portal!"),
            text: _t("I am Zellij. Shall I show you where things are? It takes one minute."),
            yes: _t("Show me around"),
            no: _t("No thanks"),
            close: _t("Close"),
        };
    }

    showMeAround() {
        this.mascot.startTour(null, { fromGreeting: true });
    }

    noThanks() {
        this.mascot.markOnboardingDone();
    }

    dismiss() {
        // this tab only: she greets again in the next session
        browser.sessionStorage.setItem(DISMISS_KEY, "1");
        this.state.greetingDismissed = true;
    }
}
