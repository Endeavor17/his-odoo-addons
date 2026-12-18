import { reactive } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { GuideDialog } from "../guide/guide_dialog";
import { DISMISS_KEY } from "../tour/greeting";
import { runTour } from "../tour/tour";

const DISPLAYS = ["shown", "minimized", "hidden"];

export const mascotService = {
    dependencies: ["dialog", "notification", "orm"],
    start(env, { dialog, notification }) {
        const settings = user.settings || {};
        const state = reactive({
            enabled: Boolean(user.isInternalUser && session.his_mascot),
            hasGuide: Boolean(session.his_mascot?.has_guide),
            // the language model is on for this person (helpers and small talk)
            llm: Boolean(session.his_mascot?.llm),
            display: DISPLAYS.includes(settings.his_mascot_display) ? settings.his_mascot_display : "shown",
            onboardingDone: Boolean(settings.his_mascot_onboarding_done),
            panelOpen: false,
            mood: "idle",
            // angle of the splash on the ring while pointing (0deg = lower right, clockwise)
            pointAngle: 180,
            busy: false,
            typing: false,
            touring: false,
            greetingDismissed: Boolean(browser.sessionStorage.getItem(DISMISS_KEY)),
            // in memory only: gone on reload, never stored
            messages: [],
        });
        const service = {
            state,
            setDisplay(value) {
                state.display = value;
                if (value !== "shown") {
                    state.panelOpen = false;
                }
                if (value === "hidden") {
                    notification.add(_t("She is hidden. Bring her back from your user menu."), {
                        type: "info",
                    });
                }
                user.setUserSettings("his_mascot_display", value).catch(() => {});
            },
            setMood(mood) {
                state.mood = mood;
            },
            togglePanel() {
                state.panelOpen = !state.panelOpen;
            },
            markOnboardingDone() {
                if (!state.onboardingDone) {
                    state.onboardingDone = true;
                    user.setUserSettings("his_mascot_onboarding_done", true).catch(() => {});
                }
            },
            async send(text) {
                // only the text: no context, no record, no history
                return rpc("/his_mascot/message", { text }, { silent: true });
            },
            openGuide() {
                state.panelOpen = false;
                dialog.add(GuideDialog);
            },
            startTour(stepId = null) {
                return runTour(service, env, stepId);
            },
        };
        return service;
    },
};

registry.category("services").add("his_mascot", mascotService);
