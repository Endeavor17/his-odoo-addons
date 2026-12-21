import { Component, onMounted, onPatched, useRef, useState } from "@odoo/owl";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { MascotRing } from "../mascot/ring";

const MAX_CHARS = 500;
const SHOCK_MS = 1000;
// helper links are built by the server; the client still opens only these two kinds, in the same tab
const SAFE_PREFIXES = ["/odoo/", "/my/"];

export class ChatPanel extends Component {
    static template = "his_mascot.ChatPanel";
    static components = { MascotRing };
    static props = {};

    setup() {
        this.mascot = useService("his_mascot");
        this.state = useState(this.mascot.state);
        this.ui = useState(useService("ui"));
        this.local = useState({ input: "" });
        this.root = useRef("root");
        this.input = useRef("input");
        this.log = useRef("log");
        this.maxChars = MAX_CHARS;
        useHotkey("escape", () => this.close(), {
            area: () => this.root.el,
            bypassEditableProtection: true,
        });
        onMounted(() => {
            this.input.el?.focus();
            this.scrollDown();
        });
        // after each render: the newest message or the typing dots stay in view
        onPatched(() => this.scrollDown());
    }

    get labels() {
        return {
            title: _t("Oblivious"),
            subtitle: _t("Your guide to the HIS portal"),
            privacy: this.state.llm
                ? _t(
                      "Do not type personal or professional details: what you write goes to an external service."
                  )
                : _t("Do not share any personal or professional data with me."),
            hint: _t("Ask me about your leave, your requests, or where to find a screen."),
            chatLabel: _t("Chat, not from the ERP"),
            minimize: _t("Minimise"),
            hide: _t("Hide"),
            close: _t("Close"),
            placeholder: _t("Write a message..."),
            send: _t("Send"),
            tour: _t("Replay the tour"),
            guide: _t("Open the guide"),
            showMe: _t("Show me"),
            typing: _t("Oblivious is typing"),
            welcome: _t("Hello! Ask me where things are, or pick one of the actions below."),
        };
    }

    get ringSize() {
        return this.ui.isSmall ? 64 : 96;
    }

    close() {
        this.state.panelOpen = false;
    }

    minimize() {
        this.mascot.setDisplay("minimized");
    }

    hide() {
        this.mascot.setDisplay("hidden");
    }

    replayTour() {
        this.close();
        this.mascot.startTour();
    }

    openGuide() {
        this.mascot.openGuide();
    }

    showMe(stepId) {
        this.close();
        this.mascot.startTour(stepId);
    }

    safeUrl(url) {
        return typeof url === "string" && SAFE_PREFIXES.some((prefix) => url.startsWith(prefix))
            ? url
            : false;
    }

    isExternal(url) {
        return url.startsWith("https://");
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.send();
        }
    }

    scrollDown() {
        if (this.log.el) {
            this.log.el.scrollTop = this.log.el.scrollHeight;
        }
    }

    push(message) {
        this.state.messages.push({ id: this.state.messages.length + 1, ...message });
    }

    async send() {
        const text = this.local.input.trim();
        if (!text || this.state.busy) {
            return;
        }
        this.local.input = "";
        this.push({ fromMe: true, text });
        this.state.busy = true;
        this.state.typing = true;
        this.mascot.setMood("thinking");
        let reply;
        try {
            reply = await this.mascot.send(text.slice(0, MAX_CHARS));
        } catch {
            reply = null;
        }
        if (!reply || !reply.kind) {
            reply = {
                kind: "fallback",
                text: _t(
                    "Please excuse my ignorance, the Digital Transformation team is working on adding more intelligence to me once capacity allows it."
                ),
            };
        }
        if (reply.kind === "joke") {
            await this.joke(reply);
        } else if (reply.kind === "card") {
            this.state.typing = false;
            this.push({
                card: {
                    title: reply.title || "",
                    lines: Array.isArray(reply.lines) ? reply.lines : [],
                    link: reply.link || false,
                },
            });
        } else if (reply.kind === "chat") {
            this.state.typing = false;
            this.push({ text: reply.text, chat: true });
        } else {
            this.state.typing = false;
            this.push({
                text: reply.text,
                linkUrl: reply.link_url || false,
                linkLabel: reply.link_label || false,
                tourStepId: reply.tour_step_id || false,
            });
        }
        this.state.typing = false;
        this.state.busy = false;
        this.mascot.setMood("idle");
        this.input.el?.focus();
    }

    async joke(reply) {
        const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
        const delay = Math.max(Number(reply.delay) || 0, 0);
        this.state.typing = false;
        this.mascot.setMood("shocked");
        this.push({ text: reply.messages[0] });
        this.state.typing = true;
        await wait(Math.min(SHOCK_MS, delay));
        this.mascot.setMood("thinking");
        await wait(Math.max(delay - SHOCK_MS, 0));
        this.state.typing = false;
        this.push({ text: reply.messages[1] });
    }
}
