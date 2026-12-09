import { patch } from "@web/core/utils/patch";
import { CogMenu } from "@web/search/cog_menu/cog_menu";

// Gear menu items added by other modules in JS that don't fit a service order: uploading a
// request for quotation (sale) and requesting a signature (sign, when installed).
const HIDDEN_ON_SERVICE_ORDERS = ["QuotationRequestUploader", "SignRequestCogMenu"];

patch(CogMenu.prototype, {
    async _registryItems() {
        const items = await super._registryItems(...arguments);
        const arch = this.env.config?.viewArch;
        if (!arch?.classList?.contains("o_sale_service_order")) {
            return items;
        }
        return items.filter((item) => !HIDDEN_ON_SERVICE_ORDERS.includes(item.key));
    },
});
