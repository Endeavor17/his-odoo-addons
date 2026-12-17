// Les mots de WhatsApp : « Groupes » et « Discussions » au lieu de
// « Canaux » et « Messages directs ». Seuls les libelles changent.
import { DiscussSidebarCategory } from "@mail/discuss/core/public_web/discuss_sidebar_categories";
import { MessagingMenu } from "@mail/core/public_web/messaging_menu";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(DiscussSidebarCategory.prototype, {
    get hisCategoryName() {
        const names = { channels: _t("Groups"), chats: _t("Chats") };
        return names[this.category.id] ?? this.category.name;
    },
});

patch(MessagingMenu.prototype, {
    get _tabs() {
        const tabs = super._tabs;
        const channels = tabs.find((tab) => tab.id === "channel");
        if (channels) {
            channels.label = _t("Groups");
        }
        return tabs;
    },
});
