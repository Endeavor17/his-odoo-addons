// Ses propres messages a droite dans Discuss aussi, pas seulement dans la
// petite fenetre de discussion ; seulement dans un fil de discussion.
import { Message } from "@mail/core/common/message";

import { patch } from "@web/core/utils/patch";

patch(Message.prototype, {
    get isAlignedRight() {
        return (
            super.isAlignedRight ||
            Boolean(
                // Pas dans les panneaux (epingles, recherche) : Odoo y garde tout a gauche.
                !this.env.messageCard &&
                    this.env.inDiscussApp &&
                    this.props.message.isSelfAuthored &&
                    this.props.thread?.model === "discuss.channel"
            )
        );
    },
    get attClass() {
        return {
            ...super.attClass,
            "o-his-alignedRight": this.isAlignedRight && !this.env.inChatWindow,
        };
    },
});
