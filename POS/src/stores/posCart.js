import { useInvoice } from "@/composables/useInvoice"
import { usePOSOffersStore } from "@/stores/posOffers"
import { usePOSSettingsStore } from "@/stores/posSettings"
import { parseError } from "@/utils/errorHandler"
import { call } from "@/utils/apiWrapper"
import {
	checkStockAvailability,
	formatStockError,
} from "@/utils/stockValidator"
import { useToast } from "@/composables/useToast"
import { defineStore } from "pinia"
import { computed, nextTick, ref, toRaw, watch } from "vue"

export const usePOSCartStore = defineStore("posCart", () => {
	// Use the existing invoice composable for core functionality
	const {
		invoiceItems,
		customer,
		subtotal,
		totalTax,
		totalDiscount,
		grandTotal,
		posProfile,
		posOpeningShift,
		payments,
		salesTeam,
		financeLenderPayments,
		financeLenderOptions,
		invoiceAdvances,
		additionalDiscount,
		discountLedger,
		taxInclusive,
		taxRules,
		remarks,
		idempotencyKey,
		addItem: addItemToInvoice,
		removeItem,
		updateItemQuantity: updateInvoiceItemQuantity,
		submitInvoice,
		clearCart: clearInvoiceCart,
		loadTaxRules,
		updateTaxesForCustomer,
		setTaxInclusive,
		setDefaultCustomer,
		applyDiscount,
		removeDiscount,
		couponCode,
		applyOffersResource,
		getItemDetailsResource,
		recalculateItem,
		rebuildIncrementalCache,
		currentTaxTemplate,
		isInterState,
		preloadFinanceLenders,
	} = useInvoice()

	const offersStore = usePOSOffersStore()
	const settingsStore = usePOSSettingsStore()

	// Additional cart state
	const pendingItem = ref(null)
	const pendingItemQty = ref(1)
	const appliedOffers = ref([])
	const appliedCoupon = ref(null)
	const selectionMode = ref("uom") // 'uom' or 'variant'
	const suppressOfferReapply = ref(false)
	const currentDraftId = ref(null)

	// Toast composable
	const { showSuccess, showError, showWarning } = useToast()

	// Computed
	const itemCount = computed(() => invoiceItems.value.length)
	const isEmpty = computed(() => invoiceItems.value.length === 0)
	const hasCustomer = computed(() => !!customer.value)

	// Actions
	function addItem(item, qty = 1, autoAdd = false, currentProfile = null) {
		// Check stock availability before adding to cart
		// Skip validation for batch/serial items - they have their own validation in the dialog
		// Check for stock items AND Product Bundles (bundles now have calculated stock)
		// Also check items with actual_qty defined (catches misconfigured items)

		// Determine if this item should be validated for stock
		// Include: stock items, bundles, OR items with actual_qty defined (catches misconfigured items)
		// CRITICAL: If is_stock_item is explicitly false/0, we must skip validation even if actual_qty exists
		const isNonStockItem = item.is_stock_item === 0 || item.is_stock_item === false
		const hasActualQty = item.actual_qty !== undefined || item.stock_qty !== undefined
		const shouldValidateStock = !isNonStockItem && (item.is_stock_item || item.is_bundle || hasActualQty)

		if (currentProfile && !autoAdd && settingsStore.shouldEnforceStockValidation() && shouldValidateStock && !item.has_serial_no && !item.has_batch_no) {
			const warehouse = item.warehouse || currentProfile.warehouse
			const actualQty =
				item.actual_qty !== undefined ? item.actual_qty : item.stock_qty || 0

			if (warehouse && actualQty !== undefined && actualQty !== null) {
				const stockCheck = checkStockAvailability({
					itemCode: item.item_code,
					qty: qty,
					warehouse: warehouse,
					actualQty: actualQty,
				})

				if (!stockCheck.available) {
					const itemType = item.is_bundle ? "Bundle" : "Item"
					const errorMsg = formatStockError(
						item.item_name,
						qty,
						stockCheck.actualQty,
						warehouse,
					)

					throw new Error(errorMsg.replace("Item", itemType))
				}
			}
		}

		// Add item to cart - no toast notification for performance
		const existingPromotionalItem = invoiceItems.value.find(
			(row) => row.item_code === item.item_code &&
				(row.uom || row.stock_uom) === (item.uom || item.stock_uom) &&
				row.promotion_max_qty > 0,
		)
		if (existingPromotionalItem &&
			Number(existingPromotionalItem.quantity || 0) + Number(qty || 0) > Number(existingPromotionalItem.promotion_max_qty)) {
			const regularItem = invoiceItems.value.find(
				(row) => row.item_code === item.item_code &&
					(row.uom || row.stock_uom) === (item.uom || item.stock_uom) &&
					!row.promotion_max_qty && !row.is_free_item,
			)
			if (regularItem) {
				updateInvoiceItemQuantity(
					regularItem.item_code,
					Number(regularItem.quantity || 0) + Number(qty || 0),
					regularItem.uom,
					regularItem._rowId,
				)
			} else {
				addItemToInvoice({ ...item, force_new_cart_line: true }, qty)
			}
			return true
		}

		addItemToInvoice(item, qty)
		return true
	}

	function updateItemQuantity(itemCode, quantity, uom = null, rowId = null) {
		const item = rowId
			? invoiceItems.value.find((row) => row._rowId === rowId)
			: invoiceItems.value.find(
				(row) => row.item_code === itemCode && (!uom || row.uom === uom),
			)
		const requestedQty = Number.parseFloat(quantity) || 1
		if (item?.promotion_max_qty > 0 && requestedQty > Number(item.promotion_max_qty)) {
			showWarning(__("Add another eligible item before increasing this promotional item."))
			return false
		}
		updateInvoiceItemQuantity(itemCode, requestedQty, uom, rowId)
		return true
	}

	function clearCart() {
		clearInvoiceCart()
		customer.value = null
		appliedOffers.value = []
		appliedCoupon.value = null
		currentDraftId.value = null
	}

	function setCustomer(selectedCustomer) {
		console.log('[setCustomer] Called with:', selectedCustomer)
		customer.value = selectedCustomer

		// Update tax rules based on customer's GST state (intra vs inter-state)
		if (selectedCustomer) {
			const customerName = selectedCustomer?.name || selectedCustomer
			console.log('[setCustomer] Calling updateTaxesForCustomer with:', customerName)
			updateTaxesForCustomer(customerName)
		}
	}

	function setPendingItem(item, qty = 1, mode = "uom") {
		pendingItem.value = item
		pendingItemQty.value = qty
		selectionMode.value = mode
	}

	function clearPendingItem() {
		pendingItem.value = null
		pendingItemQty.value = 1
		selectionMode.value = "uom"
	}

	// Discount & Offer Management
	function applyDiscountToCart(discount) {
		clearCouponItemDiscounts()
		if (discount?.mode === "item") {
			// ERPNext Coupon Code: discount goes on the eligible item lines
			removeDiscount()
			applyCouponItemDiscounts(discount.item_discounts, discount.pricing_rule)
			couponCode.value = discount.code
			_couponCartKey = buildCouponCartKey()
		} else {
			applyDiscount(discount)
		}
		appliedCoupon.value = discount
		showSuccess(__('{0} applied successfully', [discount.name]))
	}

	function removeDiscountFromCart() {
		suppressOfferReapply.value = true
		appliedOffers.value = []
		clearCouponItemDiscounts()
		removeDiscount()
		appliedCoupon.value = null
		_couponCartKey = ""
		showSuccess(__("Discount has been removed from cart"))
	}

	// ---- ERPNext Coupon Code (item-level) support ----
	let _couponCartKey = ""
	let _couponRevalidating = false

	function buildCouponCartKey() {
		return invoiceItems.value
			.map((i) => `${i.item_code}:${i.quantity}:${i.price_list_rate || i.rate}:${i.is_free_item ? 1 : 0}`)
			.join(",")
	}

	function clearCouponItemDiscounts() {
		let changed = false
		invoiceItems.value.forEach((item) => {
			if (!item._couponOriginal) return
			item.discount_percentage = item._couponOriginal.discount_percentage
			item.discount_amount = item._couponOriginal.discount_amount
			delete item._couponOriginal
			item._couponPricingRules = []
			recalculateItem(item)
			changed = true
		})
		if (changed) rebuildIncrementalCache()
	}

	function applyCouponItemDiscounts(lines, pricingRule) {
		for (const line of lines || []) {
			const item = invoiceItems.value[line.index]
			if (!item || item.item_code !== line.item_code) continue
			// Don't stack on top of an offer / pricing rule already on this line
			const otherRules = (item.pricing_rules || []).filter((r) => r !== pricingRule)
			if (otherRules.length || (item._promotionPricingRules || []).length) continue

			item._couponOriginal = {
				discount_percentage: item.discount_percentage || 0,
				discount_amount: item.discount_amount || 0,
			}
			item.discount_percentage = Number.parseFloat(line.discount_percentage) || 0
			item.discount_amount = Number.parseFloat(line.discount_amount) || 0
			item._couponPricingRules = pricingRule ? [pricingRule] : []
			recalculateItem(item)
		}
		rebuildIncrementalCache()
	}

	function cartItemsForCoupon() {
		return invoiceItems.value.map((i) => {
			const original = i._couponOriginal
			return {
				item_code: i.item_code,
				quantity: i.quantity,
				rate: i.rate,
				price_list_rate: i.price_list_rate,
				discount_amount: original ? original.discount_amount : i.discount_amount,
				is_free_item: i.is_free_item,
			}
		})
	}

	/** Re-check an applied ERPNext coupon after the cart changes. */
	async function revalidateItemCoupon() {
		const coupon = appliedCoupon.value
		if (!coupon || coupon.mode !== "item" || _couponRevalidating) return
		const key = buildCouponCartKey()
		if (key === _couponCartKey) return

		_couponRevalidating = true
		try {
			const response = await call("pos_next.api.offers.validate_coupon", {
				coupon_code: coupon.code,
				customer: customer.value?.name || customer.value,
				company: posProfile.value?.company || coupon.coupon?.company,
				items: JSON.stringify(cartItemsForCoupon()),
			})
			const result = response?.message || response
			// Cart may have been cleared / coupon removed meanwhile
			if (appliedCoupon.value !== coupon) return

			clearCouponItemDiscounts()
			if (!result?.valid) {
				removeDiscount()
				appliedCoupon.value = null
				_couponCartKey = ""
				if (invoiceItems.value.length) {
					showWarning(__("Coupon {0} removed: {1}", [coupon.code, result?.message || ""]))
				}
				return
			}
			const updated = result.coupon
			applyCouponItemDiscounts(updated.item_discounts, updated.pricing_rule)
			coupon.amount = updated.calculated_discount
			coupon.item_discounts = updated.item_discounts
			coupon.coupon = updated
			_couponCartKey = buildCouponCartKey()
		} catch (error) {
			console.error("Error re-validating coupon:", error)
		} finally {
			_couponRevalidating = false
		}
	}

	function buildInvoiceDataForOffers(currentProfile) {
		// Use toRaw() to ensure we get current, non-reactive values (prevents stale cached quantities)
		const rawItems = toRaw(invoiceItems.value)

		return {
			doctype: "Sales Invoice",
			pos_profile: posProfile.value,
			customer:
				customer.value?.name || customer.value || currentProfile?.customer,
			company: currentProfile?.company,
			selling_price_list: currentProfile?.selling_price_list,
			currency: currentProfile?.currency,
			discount_amount: additionalDiscount.value || 0,
			coupon_code: appliedCoupon.value?.name || "",
			items: rawItems.map((item) => ({
				item_code: item.item_code,
				item_name: item.item_name,
				qty: item.quantity,
				rate: item.rate,
				uom: item.uom,
				warehouse: item.warehouse,
				conversion_factor: item.conversion_factor || 1,
				price_list_rate: item.price_list_rate || item.rate,
				discount_percentage: item.discount_percentage || 0,
				discount_amount: item.discount_amount || 0,
			})),
		}
	}

	function applyServerDiscounts(serverItems) {
		if (!Array.isArray(serverItems)) {
			return false
		}

		// Server returns items in same order as sent - match by array index
		// This correctly handles duplicate SKUs (same item_code in cart multiple times)
		let hasDiscounts = false

		invoiceItems.value.forEach((item, index) => {
			const serverItem = serverItems[index] || {}
			item.posa_offers = serverItem.posa_offers || null
			item.custom_pos_offer_type = serverItem.custom_pos_offer_type || null
			item.posa_offer_applied = serverItem.posa_offer_applied ? 1 : 0
			const serverDiscountPercentage =
				Number.parseFloat(serverItem.discount_percentage) || 0
			const serverDiscountAmount = Number.parseFloat(serverItem.discount_amount) || 0
			const hasServerDiscount = serverDiscountPercentage > 0 || serverDiscountAmount > 0

			// Check if server applied pricing rules to this item
			const hasPricingRules = serverItem.pricing_rules &&
				Array.isArray(serverItem.pricing_rules) &&
				serverItem.pricing_rules.length > 0

			if (hasPricingRules || hasServerDiscount) {
				// Server found a pricing rule - apply server discount
				item.discount_percentage = serverDiscountPercentage
				item.discount_amount = serverDiscountAmount
				hasDiscounts = hasServerDiscount
			} else {
				// No pricing rules matched for this item
				// Preserve existing manual discount (don't overwrite with server's 0)
				// This fixes the bug where manual discounts are lost when customer changes
			}

			// Recalculate item (from useInvoice)
			item.pricing_rules = hasPricingRules ? serverItem.pricing_rules : []
			recalculateItem(item)
		})

		// Rebuild cache after bulk operation
		rebuildIncrementalCache()

		return hasDiscounts
	}

	/**
	 * Parses the backend offer response and applies free item quantities to cart items
	 *
	 * @param {Array} freeItems - Array of free items from backend (e.g., [{item_code, qty, uom}])
	 * @returns {void}
	 *
	 * @example
	 * // Backend returns: [{ item_code: "SKU001", qty: 1, uom: "Nos" }]
	 * // Cart has: [{ item_code: "SKU001", quantity: 2, uom: "Nos" }]
	 * // Result: Cart item gets free_qty = 1 (shown as "2 items + 1 FREE")
	 */
	function processFreeItems(freeItems) {
		// Restore any product rate changed by a previously applied rule.
		invoiceItems.value.forEach((item) => {
			item.free_qty = 0
			item._promotionPricingRules = []
			item.promotion_qty = 0
			item.promotion_max_qty = 0
			item.promotion_rate = 0
			if (item._promotionSetFreeItem) {
				item.is_free_item = item._promotionOriginalIsFreeItem || 0
				delete item._promotionSetFreeItem
				delete item._promotionOriginalIsFreeItem
			}
			if (item._promotionOriginal) {
				item.rate = item._promotionOriginal.rate
				item.discount_amount = item._promotionOriginal.discount_amount
				item.discount_percentage = item._promotionOriginal.discount_percentage
				delete item._promotionOriginal
			}
		})

		if (!Array.isArray(freeItems) || freeItems.length === 0) {
			invoiceItems.value.forEach((item) => recalculateItem(item))
			rebuildIncrementalCache()
			return
		}

		const singleItemSelections = new Map(
			appliedOffers.value
				.filter((entry) => entry.offer?.custom_applicable_in_single_item)
				.map((entry) => [
					entry.offer.name || entry.offer.promotional_scheme || entry.code,
					entry.offer.selected_product_item || null,
				]),
		)
		const consumedSingleItemSchemes = new Set()

		for (const freeItem of freeItems) {
			const promotionalQty = Number.parseFloat(freeItem.qty) || 0
			if (promotionalQty <= 0) continue

			const cartItem = invoiceItems.value.find(
				(item) => item.item_code === freeItem.item_code &&
					(item.uom || item.stock_uom) === (freeItem.uom || freeItem.stock_uom),
			)
			if (!cartItem) continue

			const schemeName = freeItem.applied_promotional_scheme
			const isSingleItemScheme = schemeName && singleItemSelections.has(schemeName)
			const selectedProductItem = isSingleItemScheme ? singleItemSelections.get(schemeName) : null
			if (selectedProductItem && freeItem.item_code !== selectedProductItem) continue
			if (isSingleItemScheme && consumedSingleItemSchemes.has(schemeName)) continue
			if (isSingleItemScheme) consumedSingleItemSchemes.add(schemeName)

			cartItem._promotionOriginalIsFreeItem = cartItem.is_free_item || 0
			cartItem.is_free_item = 1
			cartItem._promotionSetFreeItem = true

			const promotionalRate = Number.parseFloat(freeItem.rate ?? freeItem.free_item_rate)
			if (Number.isFinite(promotionalRate) && promotionalRate > 0) {
				const originalRate = Number.parseFloat(cartItem.price_list_rate || cartItem.rate) || 0
				const effectivePromotionalQty = isSingleItemScheme ? Math.min(promotionalQty, 1) : promotionalQty
				const currentQty = Number.parseFloat(cartItem.quantity) || 0
				const discountedQty = Math.min(effectivePromotionalQty, currentQty)

				if (discountedQty > 0 && discountedQty < currentQty) {
					const regularItem = {
						...cartItem,
						quantity: currentQty - discountedQty,
						discount_amount: 0,
						discount_percentage: 0,
						is_free_item: 0,
						promotion_qty: 0,
						promotion_max_qty: 0,
						promotion_rate: 0,
						_rowId: Date.now() + "-" + Math.random().toString(36).slice(2),
					}
					delete regularItem._promotionOriginal
					delete regularItem._promotionOriginalIsFreeItem
					delete regularItem._promotionSetFreeItem
					regularItem._promotionPricingRules = []

					if (cartItem.serial_no && Number.isInteger(discountedQty)) {
						const serials = cartItem.serial_no.split("\n").filter((serial) => serial.trim())
						cartItem.serial_no = serials.slice(0, discountedQty).join("\n")
						regularItem.serial_no = serials.slice(discountedQty).join("\n")
					}

					cartItem.quantity = discountedQty
					const cartIndex = invoiceItems.value.indexOf(cartItem)
					invoiceItems.value.splice(cartIndex + 1, 0, regularItem)
				}

				cartItem._promotionOriginal = {
					rate: cartItem.rate,
					discount_amount: cartItem.discount_amount || 0,
					discount_percentage: cartItem.discount_percentage || 0,
				}
				cartItem.promotion_qty = discountedQty
				cartItem.promotion_max_qty = effectivePromotionalQty
				cartItem.promotion_rate = promotionalRate
				cartItem.rate = originalRate
				cartItem.discount_amount = Math.max(0, (originalRate - promotionalRate) * discountedQty)
				const lineBaseAmount = originalRate * (Number.parseFloat(cartItem.quantity) || 0)
				cartItem.discount_percentage = lineBaseAmount > 0
					? (cartItem.discount_amount / lineBaseAmount) * 100
					: 0
			} else {
				cartItem.free_qty = promotionalQty
			}
			const ruleNames = Array.isArray(freeItem.pricing_rules)
				? freeItem.pricing_rules
				: [freeItem.pricing_rules].filter(Boolean)
			cartItem._promotionPricingRules.push(...ruleNames)
		}

		invoiceItems.value.forEach((item) => recalculateItem(item))
		rebuildIncrementalCache()
	}

	/**
	 * Extracts and normalizes the offer response from backend
	 *
	 * @param {Object} response - Raw API response from backend
	 * @param {Array} fallbackRules - Default rules to use if none returned
	 * @returns {Object} Normalized response with items, freeItems, and appliedRules
	 */
	function parseOfferResponse(response, fallbackRules = []) {
		const payload = response?.message || response || {}

		return {
			items: Array.isArray(payload.items) ? payload.items : [],
			freeItems: Array.isArray(payload.free_items) ? payload.free_items : [],
			appliedRules: Array.isArray(payload.applied_pricing_rules) && payload.applied_pricing_rules.length
				? payload.applied_pricing_rules
				: fallbackRules
		}
	}

	function getOfferRuleNames(offer) {
		return Array.isArray(offer?.rule_names) && offer.rule_names.length
			? offer.rule_names
			: [offer?.name].filter(Boolean)
	}

	function getAppliedOfferCodes() {
		return appliedOffers.value.map((entry) => entry.code)
	}

	function getAppliedRuleNames(entries = appliedOffers.value) {
		return [...new Set(entries.flatMap((entry) =>
			Array.isArray(entry.rules) && entry.rules.length ? entry.rules : [entry.code],
		))]
	}

	function filterActiveOffers(appliedRuleNames = []) {
		if (!Array.isArray(appliedRuleNames) || appliedRuleNames.length === 0) {
			appliedOffers.value = []
			return
		}

		appliedOffers.value = appliedOffers.value.filter((entry) => {
			const rules = Array.isArray(entry.rules) && entry.rules.length ? entry.rules : [entry.code]
			return rules.some((ruleName) => appliedRuleNames.includes(ruleName))
		})
	}

	async function applyOffer(offer, currentProfile, offersDialogRef = null) {
		if (!offer) {
			console.error("No offer provided")
			offersDialogRef?.resetApplyingState()
			return false
		}

		const offerCode = offer.name
		const offerRuleNames = getOfferRuleNames(offer)
		const existingCodes = getAppliedOfferCodes()
		const existingRuleNames = getAppliedRuleNames()
		const alreadyApplied = existingCodes.includes(offerCode)

		if (alreadyApplied) {
			return await removeOffer(offerCode, currentProfile, offersDialogRef)
		}

		if (!posProfile.value || invoiceItems.value.length === 0) {
			showWarning(__("Add items to the cart before applying an offer."))
			offersDialogRef?.resetApplyingState()
			return false
		}

		if (!offer.custom_applicable_in_single_item && (offer.required_product_items || []).length) {
			const eligibility = offersStore.checkOfferEligibility(offer)
			if (!eligibility.eligible) {
				showWarning(eligibility.reason)
				offersDialogRef?.resetApplyingState()
				return false
			}
		}

		try {
			const invoiceData = buildInvoiceDataForOffers(currentProfile)
			const offerNames = [...new Set([...existingRuleNames, ...offerRuleNames])]

			const response = await applyOffersResource.submit({
				invoice_data: invoiceData,
				selected_offers: offerNames,
			})

			const { items: responseItems, freeItems, appliedRules } =
				parseOfferResponse(response, offerNames)

			suppressOfferReapply.value = true
			applyServerDiscounts(responseItems)
			processFreeItems(freeItems)

			filterActiveOffers(appliedRules)

			const offerApplied = offerRuleNames.every((ruleName) => appliedRules.includes(ruleName))

			if (!offerApplied) {
				// No new offer applied - restore previous state without new offer
				if (existingRuleNames.length) {
					try {
						const rollbackResponse = await applyOffersResource.submit({
							invoice_data: invoiceData,
							selected_offers: existingRuleNames,
						})
						const {
							items: rollbackItems,
							freeItems: rollbackFreeItems,
							appliedRules: rollbackRules,
						} = parseOfferResponse(rollbackResponse, existingRuleNames)

						applyServerDiscounts(rollbackItems)
						processFreeItems(rollbackFreeItems)
						filterActiveOffers(rollbackRules)
					} catch (rollbackError) {
						console.error("Error rolling back offers:", rollbackError)
					}
				}

				showWarning(__("Your cart doesn't meet the requirements for this offer."))
				offersDialogRef?.resetApplyingState()
				return false
			}

			const offerRuleCodes = appliedRules.filter((ruleName) => offerRuleNames.includes(ruleName))

			const updatedEntries = appliedOffers.value.filter(
				(entry) => entry.code !== offerCode,
			)
			updatedEntries.push({
				name: offer.title || offer.name,
				code: offerCode,
				offer, // Store full offer object for validation
				source: "manual",
				applied: true,
				rules: offerRuleCodes,
				// Store constraints for quick validation
				min_qty: offer.min_qty,
				max_qty: offer.max_qty,
				min_amt: offer.min_amt,
				max_amt: offer.max_amt,
			})
			appliedOffers.value = updatedEntries

			// Reprocess after storing the cashier selection so the first application
			// is locked to that product as well as all later recalculations.
			processFreeItems(freeItems)

			showSuccess(__('{0} applied successfully', [(offer.title || offer.name)]))

			return true
		} catch (error) {
			console.error("Error applying offer:", error)
			showError(__("Failed to apply offer. Please try again."))
			offersDialogRef?.resetApplyingState()
			return false
		}
	}

	async function removeOffer(
		offer,
		currentProfile = null,
		offersDialogRef = null,
	) {
		const offerCode =
			typeof offer === "string" ? offer : offer?.name || offer?.code

		if (!offerCode) {
			// Remove all offers
			suppressOfferReapply.value = true
			appliedOffers.value = []
			processFreeItems([]) // Remove all free items
			removeDiscount()
			showSuccess(__("Offer has been removed from cart"))
			offersDialogRef?.resetApplyingState()
			return true
		}

		const remainingOffers = appliedOffers.value.filter(
			(entry) => entry.code !== offerCode,
		)
		const remainingCodes = remainingOffers.map((entry) => entry.code)
		const remainingRuleNames = getAppliedRuleNames(remainingOffers)

		if (remainingCodes.length === 0) {
			suppressOfferReapply.value = true
			appliedOffers.value = []
			processFreeItems([]) // Remove all free items
			removeDiscount()
			showSuccess(__("Offer has been removed from cart"))
			offersDialogRef?.resetApplyingState()
			return true
		}

		try {
			const invoiceData = buildInvoiceDataForOffers(currentProfile)

			const response = await applyOffersResource.submit({
				invoice_data: invoiceData,
				selected_offers: remainingRuleNames,
			})

			const { items: responseItems, freeItems, appliedRules } =
				parseOfferResponse(response, remainingRuleNames)

			suppressOfferReapply.value = true
			applyServerDiscounts(responseItems)
			processFreeItems(freeItems)
			filterActiveOffers(appliedRules)

			appliedOffers.value = appliedOffers.value.filter((entry) =>
				remainingCodes.includes(entry.code),
			)

			showSuccess(__("Offer has been removed from cart"))
			offersDialogRef?.resetApplyingState()
			return true
		} catch (error) {
			console.error("Error removing offer:", error)
			showError(__("Failed to update cart after removing offer."))
			offersDialogRef?.resetApplyingState()
			return false
		}
	}

	/**
	 * Validates applied offers and removes invalid ones when cart changes
	 * This function is called automatically when items are added/removed or quantities change
	 */
	async function reapplyOffer(currentProfile) {
		// Clear offers if cart is empty
		if (invoiceItems.value.length === 0 && appliedOffers.value.length) {
			appliedOffers.value = []
			processFreeItems([]) // Remove all free items when cart is empty
			return
		}

		// Skip revalidation if suppressed (e.g., during offer application)
		if (suppressOfferReapply.value) {
			suppressOfferReapply.value = false
			return
		}

		// Only validate if there are applied offers
		if (appliedOffers.value.length === 0 || invoiceItems.value.length === 0) {
			return
		}

		try {
			// Build current cart snapshot for validation
			const cartSnapshot = buildCartSnapshot()

			// Check each applied offer against current cart state
			const invalidOffers = []
			for (const appliedOffer of appliedOffers.value) {
				const offer = appliedOffer.offer
				if (!offer) continue

				// Use offersStore to check eligibility
				offersStore.updateCartSnapshot(cartSnapshot)
				const { eligible, reason } = offersStore.checkOfferEligibility(offer)

				if (!eligible) {
					invalidOffers.push({
						...appliedOffer,
						reason
					})
				}
			}

			// If any offers are invalid, remove them and reapply remaining
			if (invalidOffers.length > 0) {
				const validOffers = appliedOffers.value
					.filter(o => !invalidOffers.find(inv => inv.code === o.code))
				const validOfferCodes = validOffers.map(o => o.code)
				const validRuleNames = getAppliedRuleNames(validOffers)

				// Show warning about removed offers
				const offerNames = invalidOffers.map(o => o.name).join(', ')
				showWarning(`Offer removed: ${offerNames}. Cart no longer meets requirements.`)

				if (validOfferCodes.length === 0) {
					// All offers invalid - clear everything
					suppressOfferReapply.value = true
					appliedOffers.value = []
					processFreeItems([])

					// Reset all item rates to original (remove discounts)
					invoiceItems.value.forEach(item => {
						if (item.pricing_rules && item.pricing_rules.length > 0) {
							item.discount_percentage = 0
							item.discount_amount = 0
							item.pricing_rules = []
							recalculateItem(item)
						}
					})
					rebuildIncrementalCache()
				} else {
					// Reapply only valid offers
					const invoiceData = buildInvoiceDataForOffers(currentProfile)
					const response = await applyOffersResource.submit({
						invoice_data: invoiceData,
						selected_offers: validRuleNames,
					})

					const { items: responseItems, freeItems, appliedRules } =
						parseOfferResponse(response, validRuleNames)

					suppressOfferReapply.value = true
					applyServerDiscounts(responseItems)
					processFreeItems(freeItems)
					filterActiveOffers(appliedRules)

					// Update appliedOffers to only include valid ones
					appliedOffers.value = appliedOffers.value.filter(entry =>
						((entry.rules || [entry.code]).some((ruleName) => appliedRules.includes(ruleName)))
					)
				}
			} else {
				// Eligible quantities may have changed, so refresh the earned freebie cap.
				const activeRuleNames = getAppliedRuleNames()
				const invoiceData = buildInvoiceDataForOffers(currentProfile)
				const response = await applyOffersResource.submit({
					invoice_data: invoiceData,
					selected_offers: activeRuleNames,
				})
				const { items: responseItems, freeItems, appliedRules } =
					parseOfferResponse(response, activeRuleNames)
				suppressOfferReapply.value = true
				applyServerDiscounts(responseItems)
				processFreeItems(freeItems)
				filterActiveOffers(appliedRules)
			}
		} catch (error) {
			console.error("Error validating offers:", error)
		}
	}

	/**
	 * Builds cart snapshot for offer validation
	 */
	function buildCartSnapshot() {
		const items = invoiceItems.value
		const totalQty = items.reduce((sum, item) => sum + (item.quantity || 0), 0)
		const itemCodes = items.map(item => item.item_code)
		const itemGroups = items.map(item => item.item_group).filter(Boolean)
		const brands = items.map(item => item.brand).filter(Boolean)
		const itemCategories = items.map(item => item.custom_item_category).filter(Boolean)

		return {
			subtotal: subtotal.value,
			itemCount: totalQty,
			itemCodes: [...new Set(itemCodes)],
			itemGroups: [...new Set(itemGroups)],
			brands: [...new Set(brands)],
			itemCategories: [...new Set(itemCategories)],
		}
	}

	async function changeItemUOM(itemCode, newUom) {
		try {
			const cartItem = invoiceItems.value.find((i) => i.item_code === itemCode)
			if (!cartItem) return

			const itemDetails = await getItemDetailsResource.submit({
				item_code: itemCode,
				pos_profile: posProfile.value,
				customer: customer.value?.name || customer.value,
				qty: cartItem.quantity,
				uom: newUom,
			})

			const uomData = cartItem.item_uoms?.find((u) => u.uom === newUom)

			cartItem.uom = newUom
			cartItem.conversion_factor =
				uomData?.conversion_factor || itemDetails.conversion_factor || 1
			cartItem.rate = itemDetails.price_list_rate || itemDetails.rate
			cartItem.price_list_rate = itemDetails.price_list_rate

			recalculateItem(cartItem)

			// Rebuild cache after item update to ensure totals are accurate
			rebuildIncrementalCache()

			showSuccess(__('Unit changed to {0}', [newUom]))
		} catch (error) {
			console.error("Error changing UOM:", error)
			showError(__("Failed to update UOM. Please try again."))
		}
	}

	async function updateItemDetails(itemCode, updatedDetails) {
		try {
			// If the caller passes a _rowId (set at item-creation time), use it as the
			// primary key so we find the exact row even when the same item_code appears
			// multiple times (e.g. two insurance items with different serials).
			const cartItem = updatedDetails._rowId
				? invoiceItems.value.find((i) => i._rowId === updatedDetails._rowId)
				: invoiceItems.value.find((i) => i.item_code === itemCode)
			if (!cartItem) {
				throw new Error("Item not found in cart")
			}

			// If UOM changed, fetch new rate from server
			if (updatedDetails.uom && updatedDetails.uom !== cartItem.uom) {
				try {
					const itemDetails = await getItemDetailsResource.submit({
						item_code: itemCode,
						pos_profile: posProfile.value,
						customer: customer.value?.name || customer.value,
						qty: updatedDetails.quantity || cartItem.quantity,
						uom: updatedDetails.uom,
					})

					const uomData = cartItem.item_uoms?.find(
						(u) => u.uom === updatedDetails.uom,
					)

					// Update with server response
					cartItem.uom = updatedDetails.uom
					cartItem.conversion_factor =
						uomData?.conversion_factor || itemDetails.conversion_factor || 1
					cartItem.rate = itemDetails.price_list_rate || itemDetails.rate
					cartItem.price_list_rate = itemDetails.price_list_rate
				} catch (error) {
					console.warn(
						"Failed to fetch UOM details, using provided rate:",
						error,
					)
					// Fall back to using the provided rate
					cartItem.uom = updatedDetails.uom
				}
			}

			// Update all provided details
			if (updatedDetails.quantity !== undefined) {
				cartItem.quantity = updatedDetails.quantity
				// A product-discount promotion can cover only part of a cart row.
				// Do not carry its derived percentage onto newly added quantities.
				if (cartItem.promotion_qty > 0 && cartItem.promotion_rate > 0) {
					const listRate = Number.parseFloat(cartItem.price_list_rate || cartItem.rate) || 0
					const entitledQty = Math.min(
						Number.parseFloat(cartItem.promotion_qty) || 0,
						Number.parseFloat(cartItem.quantity) || 0,
					)
					cartItem.discount_percentage = 0
					cartItem.discount_amount = Math.max(
						0,
						(listRate - Number.parseFloat(cartItem.promotion_rate)) * entitledQty,
					)
				}
			}
			// Don't update rate directly - let recalculateItem compute it from price_list_rate and discount
			// if (updatedDetails.rate !== undefined) {
			// 	cartItem.rate = updatedDetails.rate
			// }
			if (updatedDetails.warehouse !== undefined) {
				cartItem.warehouse = updatedDetails.warehouse
			}
			if (!cartItem.custom_restrict_discount && updatedDetails.discount_percentage !== undefined) {
				cartItem.discount_percentage = updatedDetails.discount_percentage
			}
			if (!cartItem.custom_restrict_discount && updatedDetails.discount_amount !== undefined) {
				cartItem.discount_amount = updatedDetails.discount_amount
			}
			// Update price_list_rate if provided (for UOM changes)
			if (updatedDetails.price_list_rate !== undefined) {
				cartItem.price_list_rate = updatedDetails.price_list_rate
			}
			// Update serial numbers if provided
			if (updatedDetails.serial_no !== undefined) {
				cartItem.serial_no = updatedDetails.serial_no
			}

			// Recalculate item totals (this will compute the correct rate from price_list_rate and discount)
			recalculateItem(cartItem)

			// Rebuild cache after item update to ensure totals are accurate
			rebuildIncrementalCache()

			showSuccess(__('{0} updated successfully', [cartItem.item_name]))

			return true
		} catch (error) {
			console.error("Error updating item details:", error)
			showError(parseError(error) || __("Failed to update item. Please try again."))
			return false
		}
	}

	// Performance: Cache previous item codes hash to avoid unnecessary recalculations
	let previousItemCodesHash = ""
	let cachedItemCodes = []
	let cachedItemGroups = []
	let cachedBrands = []
	let cachedItemCategories = []

	function syncOfferSnapshot() {
		// Only sync if values are initialized
		if (subtotal.value !== undefined && invoiceItems.value) {
			// Create hash for item codes to detect actual changes
			const currentHash = invoiceItems.value
				.map((item) => item.item_code)
				.join(",")

			// Only recalculate expensive operations if items actually changed
			if (currentHash !== previousItemCodesHash) {
				cachedItemCodes = invoiceItems.value.map((item) => item.item_code)
				cachedItemGroups = [
					...new Set(
						invoiceItems.value.map((item) => item.item_group).filter(Boolean),
					),
				]
				cachedBrands = [
					...new Set(
						invoiceItems.value.map((item) => item.brand).filter(Boolean),
					),
				]
				cachedItemCategories = [
					...new Set(
						invoiceItems.value.map((item) => item.custom_item_category).filter(Boolean),
					),
				]
				previousItemCodesHash = currentHash
			}

			// Calculate total quantity (sum of all item quantities, not line count)
			const totalQty = invoiceItems.value.reduce((sum, item) => {
				return sum + (item.quantity || 0)
			}, 0)

			offersStore.updateCartSnapshot({
				subtotal: subtotal.value,
				itemCount: totalQty, // Total quantity, not number of line items
				itemCodes: cachedItemCodes,
				itemGroups: cachedItemGroups,
				brands: cachedBrands,
				itemCategories: cachedItemCategories,
			})
		}
	}

	// Watch for cart changes to update offer snapshot and validate offers
	// Watch subtotal and create a reactive hash of items to detect any changes
	watch(
		[
			subtotal,
			() => invoiceItems.value.map(item => `${item.item_code}:${item.quantity}`).join(',')
		],
		async () => {
			// Defer to next tick to prevent blocking UI
			await nextTick()

			// Update offer snapshot for eligibility checking
			syncOfferSnapshot()

			// Validate applied offers - remove any that no longer meet requirements
			if (appliedOffers.value.length > 0 && posProfile.value) {
				// Get current profile from posProfile
				const currentProfile = {
					customer: customer.value?.name || customer.value,
					company: posProfile.value.company,
					selling_price_list: posProfile.value.selling_price_list,
					currency: posProfile.value.currency,
				}

				// Validate and auto-remove invalid offers
				await reapplyOffer(currentProfile)
			}

			// Keep an applied ERPNext coupon in sync with the cart
			if (appliedCoupon.value?.mode === "item") {
				await revalidateItemCoupon()
			}
		},
		{ immediate: true, flush: "post" },
	)

	return {
		// State
		invoiceItems,
		customer,
		subtotal,
		totalTax,
		totalDiscount,
		grandTotal,
		posProfile,
		posOpeningShift,
		payments,
		salesTeam,
		additionalDiscount,
		discountLedger,
		taxInclusive,
		pendingItem,
		pendingItemQty,
		appliedOffers,
		appliedCoupon,
		selectionMode,
		suppressOfferReapply,
		currentDraftId,
		financeLenderPayments,
		financeLenderOptions,
		invoiceAdvances,
		remarks, // Remarks/Narration for Sales Invoice
		idempotencyKey,
		// Computed
		itemCount,
		isEmpty,
		hasCustomer,

		// Actions
		addItem,
		removeItem,
		updateItemQuantity,
		clearCart,
		setCustomer,
		setDefaultCustomer,
		setPendingItem,
		clearPendingItem,
		loadTaxRules,
		updateTaxesForCustomer,
		setTaxInclusive,
		submitInvoice,
		applyDiscountToCart,
		removeDiscountFromCart,
		applyOffer,
		removeOffer,
		reapplyOffer,
		changeItemUOM,
		updateItemDetails,
		getItemDetailsResource,
		recalculateItem,
		rebuildIncrementalCache,
		applyOffersResource,
		buildInvoiceDataForOffers,
		preloadFinanceLenders,

		// Tax template info
		currentTaxTemplate,
		isInterState,
		taxRules,
	}
})
