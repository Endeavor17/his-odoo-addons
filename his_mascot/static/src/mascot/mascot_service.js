import { reactive } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";

const DISPLAYS = ["shown", "minimized", "hidden"];

export const mascotService = {
    dependencies: ["notification"],
    start(env, { notification }) {
        const settings = user.settings || {};
        const state = reactive({
            enabled: Boolean(user.isInternalUser && session.his_mascot),
            hasGuide: Boolean(session.his_mascot?.has_guide),
            display: DISPLAYS.includes(settings.his_mascot_display) ? settings.his_mascot_display : "shown",
            onboardingDone: Boolean(settings.his_mascot_onboarding_done),
            panelOpen: false,
            mood: "idle",
            // angle of the splash on the ring while pointing (0deg = lower right, clockwise)
            pointAngle: 180,
            busy: false,
            typing: false,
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
            // set by guide_dialog.js and tour.js, which register themselves
            openGuide() {},
            startTour() {},
        };
        return service;
    },
};

registry.category("services").add("his_mascot", mascotService);
