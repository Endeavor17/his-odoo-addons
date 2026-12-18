import { Component, onMounted, useRef } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { hidePDFJSButtons } from "@web/core/utils/pdfjs";

const GUIDE_URL = "/his_mascot/guide";

export class GuideDialog extends Component {
    static template = "his_mascot.GuideDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.iframe = useRef("iframe");
        // the PDF.js viewer Odoo ships, the way core embeds it (file_model.js, pdf_viewer_field.js)
        this.viewerUrl = `/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(GUIDE_URL)}#pagemode=none`;
        this.downloadUrl = `${GUIDE_URL}?download=1`;
        this.title = _t("Guide");
        onMounted(() => {
            const iframe = this.iframe.el;
            // core adds its style on the iframe's load: register before the load happens
            hidePDFJSButtons(iframe, { hideDownload: true });
            // Esc typed inside the viewer never reaches Odoo's hotkeys: forward it (same origin)
            iframe.addEventListener("load", () => {
                iframe.contentDocument?.addEventListener("keydown", (ev) => {
                    if (ev.key === "Escape") {
                        this.props.close();
                    }
                });
            });
        });
    }
}
