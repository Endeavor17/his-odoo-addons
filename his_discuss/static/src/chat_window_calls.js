// Le menu du nom suit la regle de l'ordinateur, puisque 4 boutons restent visibles.
import { ChatWindow } from "@mail/core/common/chat_window";

import { patch } from "@web/core/utils/patch";

patch(ChatWindow.prototype, {
    get hasActionsMenu() {
        return (
            this.partitionedActions.group.length > 0 ||
            this.partitionedActions.other.length > 0 ||
            this.partitionedActions.quick.length > 3
        );
    },
});
