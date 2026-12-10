import { patch } from "@web/core/utils/patch";
import { FormRenderer } from "@web/views/form/form_renderer";

// The service order form is wide (header, items with their texts, periods): the chatter
// always goes below it, even on large screens, so the items have the whole width.
patch(FormRenderer.prototype, {
    mailLayout() {
        const layout = super.mailLayout(...arguments);
        const arch = this.env.config?.viewArch;
        if (layout === "SIDE_CHATTER" && arch?.classList?.contains("o_sale_service_order")) {
            return "BOTTOM_CHATTER";
        }
        return layout;
    },
});
