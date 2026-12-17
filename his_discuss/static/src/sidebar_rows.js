/* global luxon */
// Dernier message et heure de chaque discussion, comme le menu de discussion
// de la barre du haut les affiche deja (meme regle de date).
import { DiscussSidebarChannel } from "@mail/discuss/core/public_web/discuss_sidebar_categories";
import { isToday } from "@mail/utils/common/dates";

import { patch } from "@web/core/utils/patch";

const { DateTime } = luxon;

patch(DiscussSidebarChannel.prototype, {
    get hisLastMessage() {
        return this.thread.newestPersistentOfAllMessage;
    },
    get hisLastTime() {
        const datetime = this.hisLastMessage?.datetime;
        if (!datetime) {
            return "";
        }
        if (isToday(datetime)) {
            return datetime.toLocaleString(DateTime.TIME_SIMPLE);
        }
        if (datetime.year === DateTime.now().year) {
            return datetime.toLocaleString({ month: "short", day: "numeric" });
        }
        return datetime.toLocaleString(DateTime.DATE_MED);
    },
});
