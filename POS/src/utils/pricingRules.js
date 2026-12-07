export function getItemPricingRules(item) {
	return [...new Set([
		...(Array.isArray(item.pricing_rules) ? item.pricing_rules : []),
		...(item._promotionPricingRules || []),
		...(item._couponPricingRules || []),
	])]
}
