import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { Component, onMounted, onWillStart, onWillUnmount, useExternalListener, useRef, useState } from "@odoo/owl";

const RENEW_EVERY = 30 * 60 * 1000; // le jeton vit une heure, Collabora previent 15 min avant
const SAVE_TIMEOUT = 60 * 1000;

// Le brouillon d'un modele dans Collabora. Le jeton part par formulaire (jamais dans l'adresse
// de la page) ; « Apply » enregistre d'abord, puis ouvre les controles de l'assistant.
export class HisTemplateEditor extends Component {
    static template = "his_report_templates.TemplateEditor";
    static components = { Layout };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.form = useRef("form");
        this.frame = useRef("frame");
        this.state = useState({ loaded: false, busy: false });
        // Garde dans l'adresse : la page rechargee (F5) rouvre le meme brouillon.
        this.draftId = Number(this.props.action.params?.draft_id) || 0;
        this.props.updateActionState?.({ draft_id: this.draftId });
        this.pendingSave = this.pendingUpload = null;
        onWillStart(async () => {
            this.session = await this.newSession();
            this.origin = new URL(this.session.url).origin;
            this.env.config.setDisplayName(this.session.name);
        });
        onMounted(() => {
            this.form.el.submit();
            this.renewal = setInterval(() => this.renewToken(), RENEW_EVERY);
        });
        onWillUnmount(() => clearInterval(this.renewal));
        useExternalListener(window, "message", (ev) => this.onMessage(ev));
    }

    newSession() {
        return this.orm.call("his.template.draft", "get_editor_session", [[this.draftId]]);
    }

    async renewToken() {
        const { token, ttl } = await this.newSession();
        this.post("Reset_Access_Token", { token, ttl: String(ttl) });
    }

    post(MessageId, Values = {}) {
        this.frame.el?.contentWindow.postMessage(
            JSON.stringify({ MessageId, SendTime: Date.now(), Values }),
            this.origin
        );
    }

    onMessage(ev) {
        if (ev.origin !== this.origin || ev.source !== this.frame.el?.contentWindow) {
            return;
        }
        let message;
        try {
            message = JSON.parse(ev.data);
        } catch {
            return;
        }
        const values = message.Values || {};
        if (message.MessageId === "App_LoadingStatus") {
            this.post("Host_PostmessageReady");
            if (values.Status === "Document_Loaded") {
                this.state.loaded = true;
            }
        } else if (message.MessageId === "App_TokenExpired") {
            this.renewToken();
        } else if (message.MessageId === "Action_Save_Resp") {
            this.pendingSave?.(values);
        } else if (message.MessageId === "Doc_LastModifiedTime") {
            this.pendingUpload?.();
        }
    }

    // Vrai une fois le fichier arrive dans Odoo (ou deja a jour), faux sinon. Collabora repond en
    // deux temps : Action_Save_Resp (son fichier est ecrit), puis Doc_LastModifiedTime (Odoo l'a recu).
    save() {
        return new Promise((resolve) => {
            const finish = (saved) => {
                clearTimeout(timer);
                this.pendingSave = this.pendingUpload = null;
                resolve(saved);
            };
            const timer = setTimeout(() => finish(false), SAVE_TIMEOUT);
            this.pendingSave = ({ success, result }) => {
                if (success) {
                    this.pendingUpload = () => finish(true);
                } else {
                    finish(result === "unmodified");
                }
            };
            this.post("Action_Save", { DontTerminateEdit: true, DontSaveIfUnmodified: true, Notify: true });
        });
    }

    async apply() {
        this.state.busy = true;
        try {
            if (!(await this.save())) {
                this.notification.add(_t("The draft could not be saved. Try again, or save it in the editor first."), {
                    type: "danger",
                });
                return;
            }
            const action = await this.orm.call("his.template.draft", "action_apply", [[this.draftId]]);
            await this.action.doAction(action, {
                onClose: (infos) => {
                    if (infos?.draftClosed) {
                        this.env.config.historyBack();
                    }
                },
            });
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("his_template_editor", HisTemplateEditor);
