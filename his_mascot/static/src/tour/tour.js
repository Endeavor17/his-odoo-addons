import { loadCSS, loadJS } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { localization } from "@web/core/l10n/localization";
import { escape } from "@web/core/utils/strings";

// Fetched only when a tour starts: a normal page load never downloads driver.js.
const LIB = "/his_mascot/static/lib/driverjs";
const APPS_BUTTON = ".o_grid_apps_menu__button";

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function shown(el) {
    const box = el.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && getComputedStyle(el).visibility !== "hidden";
}

function firstShown(selector) {
    try {
        return [...document.querySelectorAll(selector)].find(shown) || null;
    } catch {
        // a selector an admin mistyped: skip the stop, do not break the tour
        return null;
    }
}

function appsOpen() {
    return document.body.classList.contains("o_apps_menu_opened");
}

async function openApps() {
    document.querySelector(APPS_BUTTON)?.click();
    for (let i = 0; i < 20 && !document.querySelector(".o-app-menu-item"); i++) {
        await wait(100);
    }
    await wait(150);
}

function side(position) {
    const rtl = localization.direction === "rtl";
    return { start: rtl ? "right" : "left", end: rtl ? "left" : "right" }[position] || position;
}

// Splash angle on the ring: 0deg is the lower right (45deg on screen), clockwise.
function angleTowards(el) {
    const button = document.querySelector(".o_his_mascot_btn");
    if (!button || !el) {
        return 180;
    }
    const a = button.getBoundingClientRect();
    const b = el.getBoundingClientRect();
    const dx = b.left + b.width / 2 - (a.left + a.width / 2);
    const dy = b.top + b.height / 2 - (a.top + a.height / 2);
    return Math.round((Math.atan2(dy, dx) * 180) / Math.PI - 45);
}

export async function runTour(mascot, env, stepId = null) {
    const state = mascot.state;
    if (state.touring) {
        return;
    }
    state.touring = true;
    state.panelOpen = false;
    let openedApps = false;
    let tour = null;
    // Odoo's dropdowns (the app grid first) take Escape before driver.js sees it: catch it first.
    const onKeydown = (ev) => {
        if (ev.key === "Escape" && tour) {
            ev.preventDefault();
            ev.stopPropagation();
            tour.destroy();
        }
    };
    const finish = () => {
        window.removeEventListener("keydown", onKeydown, true);
        tour = null;
        state.touring = false;
        mascot.setMood("idle");
        // any tour seen, or found empty, answers the greeting's question
        mascot.markOnboardingDone();
        if (openedApps && appsOpen()) {
            document.querySelector(APPS_BUTTON)?.click();
        }
    };
    try {
        const records = await env.services.orm.call("his.mascot.tour.step", "get_steps");
        if (records.some((r) => r.open_apps) && !appsOpen() && document.querySelector(APPS_BUTTON)) {
            await openApps();
            openedApps = true;
        }
        const steps = records.map((r) => ({ ...r, el: firstShown(r.selector) })).filter((r) => r.el);
        if (!steps.length) {
            env.services.notification.add(_t("Nothing to show here"), { type: "info" });
            finish();
            return;
        }
        await Promise.all([loadJS(`${LIB}/driver.js.iife.min.js`), loadCSS(`${LIB}/driver.css`)]);
        const start = Math.max(
            steps.findIndex((s) => s.id === stepId),
            0
        );
        mascot.setMood("pointing");
        tour = window.driver.js.driver({
            steps: steps.map((s) => ({
                element: s.el,
                // driver.js writes these with innerHTML: escape every record text
                popover: {
                    title: escape(s.title),
                    description: escape(s.body),
                    side: side(s.position),
                    align: localization.direction === "rtl" ? "end" : "start",
                },
            })),
            popoverClass: "o_his_mascot_tour",
            showProgress: steps.length > 1,
            progressText: escape(_t("{{current}} of {{total}}")),
            nextBtnText: escape(_t("Next")),
            prevBtnText: escape(_t("Back")),
            doneBtnText: escape(_t("Done")),
            allowClose: true,
            // clicking the highlighted app button would close the grid under the next stops
            disableActiveInteraction: true,
            animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
            allowKeyboardControl: true,
            stagePadding: 6,
            stageRadius: 0,
            onHighlighted: (el) => {
                state.pointAngle = angleTowards(el);
            },
            onDestroyed: finish,
        });
        window.addEventListener("keydown", onKeydown, true);
        tour.drive(start);
    } catch (error) {
        finish();
        throw error;
    }
}
