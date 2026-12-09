import { createResource } from "frappe-ui"
import { computed, ref, toRaw } from "vue"
import { isOffline } from "@/utils/offline"
import { useSerialNumberStore } from "@/stores/serialNumber"
import { getItemPricingRules } from "@/utils/pricingRules"

export function useInvoice() {
	// Serial Number Store for returning serials when items are removed
	const serialStore = useSerialNumberStore()
	// State
	const invoiceItems = ref([])
	const customer = ref(null)
	const payments = ref([])
	const salesTeam = ref([]) // Sales team for Sales Invoice
	const financeLenderPayments = ref([]) // Finance Lender Payments for custom_finance_lender_payments
	const financeLenderOptions = ref([]) // Cached finance lender options for dropdown
	const invoiceAdvances = ref([]) // Advances for Sales Invoice advances child table
	const posProfile = ref(null)
	const posOpeningShift = ref(null) // POS Opening Shift name
	const additionalDiscount = ref(0)
	const discountLedger = ref([]) // Discount Ledger rows for custom_discount_ledger child table
	const couponCode = ref(null)
	const taxRules = ref([]) // Tax rules from POS Profile
	const taxInclusive = ref(false) // Tax inclusive setting from POS Settings
	const remarks = ref(null) // Remarks/Narration for Sales Invoice
	const idempotencyKey = ref('') // Per-payment-attempt UUID for deduplication
	// Performance: Incrementally maintained aggregates (updated on add/remove/change)
	// This avoids O(n) array reductions on every reactive change
	const _cachedSubtotal = ref(0)
	const _cachedTotalTax = ref(0)
	const _cachedTotalDiscount = ref(0)
	const _cachedTotalPaid = ref(0)

	// Resources
	const updateInvoiceResource = createResource({
		url: "pos_next.api.invoices.update_invoice",
		makeParams(params) {
			return { data: JSON.stringify(params.data) }
		},
		auto: false,
	})

	const submitInvoiceResource = createResource({
		url: "pos_next.api.invoices.submit_invoice",
		makeParams(params) {
			return {
				data: JSON.stringify(params.data),
			}
		},
		auto: false,
		onError(error) {
			// Store the full error details for later access
			console.error("submitInvoiceResource onError:", error)

			// Attach the resource's error data to the error object
			if (submitInvoiceResource.error) {
				error.resourceError = submitInvoiceResource.error
			}
		},
	})

	const validateCartItemsResource = createResource({
		url: "pos_next.api.invoices.validate_cart_items",
		makeParams({ items, pos_profile }) {
			return {
				items: JSON.stringify(items),
				pos_profile: pos_profile,
			}
		},
		auto: false,
	})

	const applyOffersResource = createResource({
		url: "pos_next.api.invoices.apply_offers",
		makeParams({ invoice_data, selected_offers }) {
			const params = {
				invoice_data: JSON.stringify(invoice_data),
			}

			if (selected_offers && selected_offers.length) {
				params.selected_offers = JSON.stringify(selected_offers)
			}

			return params
		},
		auto: false,
	})

	const getItemDetailsResource = createResource({
		url: "pos_next.api.items.get_item_details",
		auto: false,
	})

	const getTaxesResource = createResource({
		url: "pos_next.api.pos_profile.get_taxes",
		makeParams({ pos_profile, customer }) {
			return { pos_profile, customer }
		},
		auto: false,
	})

	const getDefaultCustomerResource = createResource({
		url: "pos_next.api.pos_profile.get_default_customer",
		makeParams({ pos_profile }) {
			return { pos_profile }
		},
		auto: false,
	})

	const cleanupDraftsResource = createResource({
		url: "pos_next.api.invoices.cleanup_old_drafts",
		auto: false,
	})

	const getFinanceLendersResource = createResource({
		url: "pos_next.api.finance_lender.search_finance_lenders",
		makeParams({ pos_profile }) {
			return {
				search_term: "",
				pos_profile: pos_profile || "",
				limit: 500,
			}
		},
		auto: false,
		onSuccess(data) {
			financeLenderOptions.value = data || []
		},
	})

	// ========================================================================
	// COMPUTED TOTALS - IMPORTANT: Subtotal uses price_list_rate (original price)
	// ========================================================================
	// Formula depends on tax_inclusive mode:
	//
	// TAX EXCLUSIVE (default):
	// - Subtotal: Sum of (price_list_rate × quantity) = net amounts
	// - Tax: Calculated and added on top
	// - Grand Total = Subtotal - Discount + Tax
	//
	// TAX INCLUSIVE:
	// - Subtotal: Sum of (price_list_rate × quantity) = gross amounts (includes tax)
	// - Tax: Extracted from prices (for display only)
	// - Grand Total = Subtotal - Discount (tax already included!)
	//
	// This ensures tax is not double-counted in inclusive mode!
	// ========================================================================
	const subtotal = computed(() => _cachedSubtotal.value)
	const totalTax = computed(() => _cachedTotalTax.value)
	const totalDiscount = computed(
		() => _cachedTotalDiscount.value + (additionalDiscount.value || 0),
	)
	const grandTotal = computed(() => {
		const discount = _cachedTotalDiscount.value + (additionalDiscount.value || 0)

		if (taxInclusive.value) {
			// Tax inclusive: Subtotal already includes tax, so don't add it again
			return _cachedSubtotal.value - discount
		} else {
			// Tax exclusive: Add tax on top of subtotal
			return _cachedSubtotal.value + _cachedTotalTax.value - discount
		}
	})
	const totalPaid = computed(() => _cachedTotalPaid.value)

	const remainingAmount = computed(() => {
		return grandTotal.value - totalPaid.value
	})

	const canSubmit = computed(() => {
		return (
			invoiceItems.value.length > 0 && remainingAmount.value <= 0.01 // Allow small rounding differences
		)
	})

	// Actions
	function addItem(item, quantity = 1) {
		const itemUom = item.uom || item.stock_uom

		// Insurance serial items (items with custom_insurance_sr_no) should never be merged
		// Each insurance item must be a separate cart line with qty=1
		const isInsuranceSerialItem = item.custom_insurance_sr_no || item.requires_insurance_sr_no
		const isPreorderItem = item.custom_pre_order_id || item.custom_preorder_code

		const existingItem = (isInsuranceSerialItem || isPreorderItem || item.force_new_cart_line) ? null : invoiceItems.value.find(
			(i) => i.item_code === item.item_code && i.uom === itemUom,
		)

		if (existingItem) {
			// Store old values before update for incremental cache adjustment
			// Use price_list_rate for subtotal calculations (before discount)
			const oldPriceListRate = existingItem.price_list_rate || existingItem.rate
			const oldAmount = existingItem.quantity * oldPriceListRate
			const oldTax = existingItem.tax_amount || 0
			const oldDiscount = existingItem.discount_amount || 0

			// For serial items, merge the serial numbers
			if (existingItem.has_serial_no && item.serial_no) {
				const existingSerials = existingItem.serial_no
					? existingItem.serial_no.split('\n').filter(s => s.trim())
					: []
				const newSerials = item.serial_no.split('\n').filter(s => s.trim())
				// Combine serials (avoid duplicates)
				const allSerials = [...new Set([...existingSerials, ...newSerials])]
				existingItem.serial_no = allSerials.join('\n')
				// For serial items, quantity must match serial count
				existingItem.quantity = allSerials.length
			} else {
				existingItem.quantity += quantity
			}
			recalculateItem(existingItem)

			// Update cache incrementally (new values - old values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = existingItem.price_list_rate || existingItem.rate
			_cachedSubtotal.value +=
				existingItem.quantity * priceListRate - oldAmount
			_cachedTotalTax.value += (existingItem.tax_amount || 0) - oldTax
			_cachedTotalDiscount.value +=
				(existingItem.discount_amount || 0) - oldDiscount
		} else {
			const newItem = {
				item_code: item.item_code,
				item_name: item.item_name,
				rate: item.rate || item.price_list_rate || 0,
				price_list_rate: item.price_list_rate || item.rate || 0,
				quantity: quantity,
				discount_amount: 0,
				discount_percentage: 0,
				tax_amount: 0,
				amount: quantity * (item.rate || item.price_list_rate || 0),
				stock_qty: item.stock_qty || 0,
				image: item.image,
				uom: item.uom || item.stock_uom,
				stock_uom: item.stock_uom,
				conversion_factor: item.conversion_factor || 1,
				warehouse: item.warehouse,
				actual_batch_qty: item.actual_batch_qty || 0,
				has_batch_no: item.has_batch_no || 0,
				has_serial_no: item.has_serial_no || 0,
				batch_no: item.batch_no,
				serial_no: item.serial_no,
				item_uoms: item.item_uoms || [], // Available UOMs for this item
				// Add item_group and brand for offer eligibility checking
				item_group: item.item_group,
				brand: item.brand,
				custom_restrict_discount: item.custom_restrict_discount ? 1 : 0,
				custom_preorder_code: item.custom_preorder_code ? 1 : 0,
				custom_pre_order_id: item.custom_pre_order_id || null,
				// Add tax template information
				item_tax_template: item.item_tax_template,
				item_tax_rate: item.item_tax_rate,
				// Add insurance serial number for insurance items
				custom_insurance_sr_no: item.custom_insurance_sr_no || null,
				custom_insurance_supplier: item.custom_insurance_supplier || null,
				custom_insurance_supplier_address: item.custom_insurance_supplier_address || null,
				custom_item_category: item.custom_item_category || null,
				requires_insurance_sr_no: item.requires_insurance_sr_no || false,
				// Stable unique row identifier — used by updateItemDetails to find the exact
				// cart row when the same item_code appears multiple times (e.g. insurance items).
				_rowId: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
			}
			invoiceItems.value.push(newItem)
			// Recalculate the newly added item to apply taxes
			recalculateItem(newItem)

			// Update cache incrementally (add new item values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = newItem.price_list_rate || newItem.rate
			_cachedSubtotal.value += newItem.quantity * priceListRate
			_cachedTotalTax.value += newItem.tax_amount || 0
			_cachedTotalDiscount.value += newItem.discount_amount || 0
		}
	}

	/**
	 * Removes an item from the invoice
	 * @param {string} itemCode - The item code to remove
	 * @param {string|null} uom - Optional UOM to match when same item exists with different UOMs.
	 *                            If provided, only removes the item with matching item_code AND uom.
	 *                            If null, removes the first item matching item_code.
	 */
	function removeItem(itemCode, uom = null, rowId = null) {
		let itemToRemove
		if (rowId) {
			itemToRemove = invoiceItems.value.find((i) => i._rowId === rowId)
		} else if (uom) {
			itemToRemove = invoiceItems.value.find(
				(i) => i.item_code === itemCode && i.uom === uom,
			)
		} else {
			itemToRemove = invoiceItems.value.find((i) => i.item_code === itemCode)
		}

		if (itemToRemove) {
			// Update cache incrementally (subtract removed item values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = itemToRemove.price_list_rate || itemToRemove.rate
			_cachedSubtotal.value -= itemToRemove.quantity * priceListRate
			_cachedTotalTax.value -= itemToRemove.tax_amount || 0
			_cachedTotalDiscount.value -= itemToRemove.discount_amount || 0

			// Return serial numbers back to cache if item has serials
			if (itemToRemove.serial_no && itemToRemove.has_serial_no) {
				serialStore.returnSerials(itemCode, itemToRemove.serial_no)
			}
		}

		if (rowId) {
			invoiceItems.value = invoiceItems.value.filter((i) => i._rowId !== rowId)
		} else if (uom) {
			invoiceItems.value = invoiceItems.value.filter(
				(i) => !(i.item_code === itemCode && i.uom === uom),
			)
		} else {
			invoiceItems.value = invoiceItems.value.filter(
				(i) => i.item_code !== itemCode,
			)
		}
	}

	/**
	 * Updates the quantity of an item in the invoice
	 * @param {string} itemCode - The item code to update
	 * @param {number} quantity - The new quantity value
	 * @param {string|null} uom - Optional UOM to match when same item exists with different UOMs.
	 *                            If provided, only updates the item with matching item_code AND uom.
	 *                            If null, updates the first item matching item_code.
	 */
	function updateItemQuantity(itemCode, quantity, uom = null, rowId = null) {
		let item
		if (rowId) {
			item = invoiceItems.value.find((i) => i._rowId === rowId)
		} else if (uom) {
			item = invoiceItems.value.find(
				(i) => i.item_code === itemCode && i.uom === uom,
			)
		} else {
			item = invoiceItems.value.find((i) => i.item_code === itemCode)
		}

		if (item) {
			// Store old values before update for incremental cache adjustment
			// Use price_list_rate for subtotal calculations (before discount)
			const oldPriceListRate = item.price_list_rate || item.rate
			const oldAmount = item.quantity * oldPriceListRate
			const oldTax = item.tax_amount || 0
			const oldDiscount = item.discount_amount || 0
			const oldQuantity = item.quantity

			const newQuantity = Number.parseFloat(quantity) || 1

			// Handle serial number items - adjust serials when quantity changes
			if (item.has_serial_no && item.serial_no) {
				const serialList = item.serial_no.split('\n').filter(s => s.trim())

				if (newQuantity < oldQuantity) {
					// Quantity decreased - return excess serials to cache
					const serialsToReturn = serialList.slice(newQuantity)
					const serialsToKeep = serialList.slice(0, newQuantity)

					if (serialsToReturn.length > 0) {
						serialStore.returnSerials(itemCode, serialsToReturn)
						item.serial_no = serialsToKeep.join('\n')
					}
				}
				// Note: Increasing quantity for serial items requires selecting new serials
				// which should be handled by reopening the serial dialog
			}

			item.quantity = newQuantity
			recalculateItem(item)

			// Update cache incrementally (new values - old values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = item.price_list_rate || item.rate
			_cachedSubtotal.value += item.quantity * priceListRate - oldAmount
			_cachedTotalTax.value += (item.tax_amount || 0) - oldTax
			_cachedTotalDiscount.value += (item.discount_amount || 0) - oldDiscount
		}
	}

	function updateItemRate(itemCode, rate) {
		const item = invoiceItems.value.find((i) => i.item_code === itemCode)
		if (item) {
			// Store old values before update for incremental cache adjustment
			// Use price_list_rate for subtotal calculations (before discount)
			const oldPriceListRate = item.price_list_rate || item.rate
			const oldAmount = item.quantity * oldPriceListRate
			const oldTax = item.tax_amount || 0
			const oldDiscount = item.discount_amount || 0

			item.rate = Number.parseFloat(rate) || 0
			recalculateItem(item)

			// Update cache incrementally (new values - old values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = item.price_list_rate || item.rate
			_cachedSubtotal.value += item.quantity * priceListRate - oldAmount
			_cachedTotalTax.value += (item.tax_amount || 0) - oldTax
			_cachedTotalDiscount.value += (item.discount_amount || 0) - oldDiscount
		}
	}

	function updateItemDiscount(itemCode, discountPercentage) {
		const item = invoiceItems.value.find((i) => i.item_code === itemCode)
		if (item) {
			if (item.custom_restrict_discount) {
				showWarning(__("Manual discounts are restricted for this item. Apply a POS Offer instead."))
				return false
			}

			// Validate discount percentage (0-100)
			let validDiscount = Number.parseFloat(discountPercentage) || 0
			if (validDiscount < 0) validDiscount = 0
			if (validDiscount > 100) validDiscount = 100

			// Store old values before update for incremental cache adjustment
			// Use price_list_rate for subtotal calculations (before discount)
			const oldPriceListRate = item.price_list_rate || item.rate
			const oldAmount = item.quantity * oldPriceListRate
			const oldTax = item.tax_amount || 0
			const oldDiscount = item.discount_amount || 0

			item.discount_percentage = validDiscount
			item.discount_amount = 0 // Let recalculateItem compute it
			recalculateItem(item)

			// Update cache incrementally (new values - old values)
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = item.price_list_rate || item.rate
			_cachedSubtotal.value += item.quantity * priceListRate - oldAmount
			_cachedTotalTax.value += (item.tax_amount || 0) - oldTax
			_cachedTotalDiscount.value += (item.discount_amount || 0) - oldDiscount
		}
	}

	function calculateDiscountAmount(discount, baseAmount = null) {
		/**
		 * ⭐ SINGLE SOURCE OF TRUTH FOR ALL DISCOUNT CALCULATIONS ⭐
		 *
		 * This function centralizes discount calculation logic.
		 * All components should use this for consistency.
		 *
		 * IMPORTANT: Discounts are ALWAYS calculated on SUBTOTAL (before tax)
		 * This ensures tax is applied AFTER discount, which is the correct order.
		 *
		 * Calculation Order:
		 * 1. Subtotal (item total)
		 * 2. - Discount (calculated here)
		 * 3. = Net Amount
		 * 4. + Tax (on net amount)
		 * 5. = Grand Total
		 *
		 * @param {Object} discount - { percentage, amount, offer }
		 * @param {Number} baseAmount - Base amount to calculate on (defaults to subtotal)
		 * @returns {Number} Calculated discount amount
		 */
		if (!discount) return 0

		const base = baseAmount !== null ? baseAmount : subtotal.value

		if (discount.percentage > 0) {
			// Percentage discount on SUBTOTAL (before tax)
			return (base * discount.percentage) / 100
		} else if (discount.amount > 0) {
			// Fixed amount discount
			return discount.amount
		}

		return 0
	}

	function applyDiscount(discount) {
		/**
		 * Apply discount as Additional Discount (grand total level)
		 * This prevents conflicts with item-level pricing rules
		 * @param {Object} discount - { percentage, amount, name, code, apply_on }
		 */
		if (!discount) return

		// Store coupon code for tracking
		couponCode.value = discount.code || discount.name

		// Use centralized calculation to handle percentage/amount and clamping
		let discountAmount = calculateDiscountAmount(discount, subtotal.value)

		// Clamp discount to subtotal (cannot exceed total)
		if (discountAmount > subtotal.value) {
			discountAmount = subtotal.value
		}

		// Ensure non-negative
		if (discountAmount < 0) {
			discountAmount = 0
		}

		// Apply discount as Additional Discount on grand total
		// This preserves item-level pricing rules while applying coupon discount
		additionalDiscount.value = discountAmount

		// Rebuild cache after applying additional discount
		rebuildIncrementalCache()
	}

	function removeDiscount() {
		/**
		 * Remove additional discount (coupon discount)
		 */
		// Clear additional discount
		additionalDiscount.value = 0

		// Clear coupon code
		couponCode.value = null

		// Rebuild cache after removing discount
		rebuildIncrementalCache()
	}

	// Performance: Cache tax calculation to avoid repeated loops
	let cachedTaxRate = 0
	let taxRulesCacheKey = ""

	function calculateTotalTaxRate() {
		// Create cache key from tax rules
		const currentKey = JSON.stringify(taxRules.value)

		// Return cached value if tax rules haven't changed
		if (currentKey === taxRulesCacheKey && cachedTaxRate !== 0) {
			return cachedTaxRate
		}

		// Calculate total tax rate
		let totalRate = 0
		if (taxRules.value && taxRules.value.length > 0) {
			for (const taxRule of taxRules.value) {
				if (
					taxRule.charge_type === "On Net Total" ||
					taxRule.charge_type === "On Previous Row Total"
				) {
					totalRate += taxRule.rate || 0
				}
			}
		}

		// Cache the result
		cachedTaxRate = totalRate
		taxRulesCacheKey = currentKey

		return totalRate
	}

	function rebuildIncrementalCache() {
		/**
		 * Rebuild cache from scratch - used when bulk operations modify all items
		 * (e.g., loading tax rules, applying discounts to all items)
		 */
		_cachedSubtotal.value = 0
		_cachedTotalTax.value = 0
		_cachedTotalDiscount.value = 0

		for (const item of invoiceItems.value) {
			// Use price_list_rate for subtotal (before discount)
			const priceListRate = item.price_list_rate || item.rate
			_cachedSubtotal.value += item.quantity * priceListRate
			_cachedTotalTax.value += item.tax_amount || 0
			_cachedTotalDiscount.value += item.discount_amount || 0
		}

		_cachedTotalPaid.value = 0
		for (const payment of payments.value) {
			_cachedTotalPaid.value += payment.amount || 0
		}
	}

	/**
	 * Recalculates all pricing fields for an invoice item.
	 *
	 * This function is the single source of truth for item-level calculations,
	 * ensuring consistency between UI display and backend invoice data.
	 *
	 * Calculation Flow:
	 * 1. Base Amount    = price_list_rate × quantity
	 * 2. Discount       = Applied based on percentage or fixed amount
	 * 3. Net Amount     = Base Amount - Discount (may include/exclude tax)
	 * 4. Tax Amount     = Calculated based on tax_inclusive mode
	 * 5. Final Amount   = Stored in item.amount for backend processing
	 *
	 * Important Design Decisions:
	 * - item.rate always reflects the original list price (price_list_rate)
	 * - Discounts are stored separately (discount_amount, discount_percentage)
	 * - This allows UI to display original prices with clear discount visibility
	 * - Backend receives calculated net rate (amount/quantity) for accurate totals
	 *
	 * Tax Modes:
	 * - Tax Inclusive: Price includes tax. Extract net = gross / (1 + tax_rate)
	 * - Tax Exclusive: Tax added on top. Tax = net × tax_rate
	 *
	 * @param {Object} item - Invoice item object with quantity, rates, and discount fields
	 */
	function recalculateItem(item) {
		// Determine the base unit price (original list price)
		const priceListRate = item.price_list_rate || item.rate
		const baseAmount = item.quantity * priceListRate

		// Calculate discount from either percentage or fixed amount
		let discountAmount = 0
		if (item.discount_percentage > 0) {
			discountAmount = (baseAmount * item.discount_percentage) / 100
		} else if (item.discount_amount > 0) {
			discountAmount = item.discount_amount
			// Sync percentage when amount is provided directly
			item.discount_percentage =
				baseAmount > 0 ? (discountAmount / baseAmount) * 100 : 0
		}
		item.discount_amount = discountAmount

		// Calculate tax based on inclusive/exclusive mode
		const totalTaxRate = calculateTotalTaxRate()
		let netAmount = 0
		let taxAmount = 0

		if (taxInclusive.value && totalTaxRate > 0) {
			// Tax-inclusive: Work backwards from gross to extract net and tax
			const grossAmount = baseAmount - discountAmount
			netAmount = grossAmount / (1 + totalTaxRate / 100)
			taxAmount = grossAmount - netAmount
		} else {
			// Tax-exclusive: Calculate tax on top of net amount
			netAmount = baseAmount - discountAmount
			taxAmount = (netAmount * totalTaxRate) / 100
		}

		// Update item fields
		item.tax_amount = taxAmount
		item.rate = priceListRate  // Preserve original price for display
		item.amount = netAmount    // Net amount for backend calculations
	}

	function addPayment(payment) {
		const amount = Number.parseFloat(payment.amount) || 0
		payments.value.push({
			mode_of_payment: payment.mode_of_payment,
			amount: amount,
			type: payment.type,
		})
		// Update cache incrementally
		_cachedTotalPaid.value += amount
	}

	function removePayment(index) {
		if (payments.value[index]) {
			// Update cache incrementally (subtract removed payment)
			_cachedTotalPaid.value -= payments.value[index].amount || 0
		}
		payments.value.splice(index, 1)
	}

	function updatePayment(index, amount) {
		if (payments.value[index]) {
			// Store old value before update for incremental cache adjustment
			const oldAmount = payments.value[index].amount || 0
			const newAmount = Number.parseFloat(amount) || 0

			payments.value[index].amount = newAmount

			// Update cache incrementally (new value - old value)
			_cachedTotalPaid.value += newAmount - oldAmount
		}
	}

	async function validateStock() {
		/**
		 * Validate stock availability before submission
		 * Returns array of errors if stock is insufficient
		 */
		// Use toRaw() to ensure we get current, non-reactive values (prevents stale cached quantities)
		const rawItems = toRaw(invoiceItems.value)

		const items = rawItems.map((item) => ({
			item_code: item.item_code,
			qty: item.quantity,
			warehouse: item.warehouse,
			conversion_factor: item.conversion_factor || 1,
			stock_qty: item.quantity * (item.conversion_factor || 1),
			is_stock_item: item.is_stock_item !== false, // default to true
		}))

		try {
			const result = await validateCartItemsResource.submit({
				items: items,
				pos_profile: posProfile.value,
			})
			return result || []
		} catch (error) {
			console.error("Stock validation error:", error)
			return []
		}
	}

	async function saveDraft() {
		/**
		 * Save invoice as draft (Step 1)
		 * This creates the invoice with docstatus=0
		 */
		// Use toRaw() to ensure we get current, non-reactive values (prevents stale cached quantities)
		const rawItems = toRaw(invoiceItems.value)
		const rawPayments = toRaw(payments.value)

		const invoiceData = {
			doctype: "Sales Invoice",
			pos_profile: posProfile.value,
			posa_pos_opening_shift: posOpeningShift.value,
			customer: customer.value?.name || customer.value,
			items: rawItems.map((item) => ({
				item_code: item.item_code,
				item_name: item.item_name,
				qty: item.quantity,
				is_free_item: item.is_free_item ? 1 : 0,
				// IMPORTANT: Rate calculation depends on tax mode and discounts
				// Tax-inclusive mode: Send gross amount (price after discount, before tax extraction)
				//   - With discount: price_list_rate - discount_amount
				//   - Without discount: price_list_rate
				//   ERPNext will extract net amount based on included_in_print_rate flag
				// Tax-exclusive mode: Send net amount (after discount, before tax addition)
				rate: taxInclusive.value
					? ((item.price_list_rate || item.rate) - (item.discount_amount || 0) / (item.quantity || 1))
					: (item.quantity > 0 ? item.amount / item.quantity : item.rate),
				price_list_rate: item.price_list_rate || item.rate,
				uom: item.uom,
				warehouse: item.warehouse,
				batch_no: item.batch_no,
				serial_no: item.serial_no,
				conversion_factor: item.conversion_factor || 1,
				discount_percentage: item.discount_percentage || 0,
				discount_amount: item.discount_amount || 0,
				posa_offers: item.posa_offers || null,
				custom_pos_offer_type: item.custom_pos_offer_type || null,
				posa_offer_applied: item.posa_offer_applied ? 1 : 0,
				pos_applied_pricing_rules: getItemPricingRules(item),
				custom_apply_pricing_rule: (
					item.posa_offer_applied || item.pricing_rules?.length > 0 ||
					item.promotion_qty > 0 || item.free_qty > 0
				) ? 1 : 0,
				custom_insurance_sr_no: item.custom_insurance_sr_no || null,
				custom_insurance_supplier: item.custom_insurance_supplier || null,
				custom_insurance_supplier_address: item.custom_insurance_supplier_address || null,
				custom_pre_order_id: item.custom_pre_order_id || null,
				// Allow zero valuation rate for insurance items (items with custom_insurance_sr_no)
				allow_zero_valuation_rate: item.custom_insurance_sr_no ? 1 : 0,
			})),
			payments: rawPayments.map((p) => ({
				mode_of_payment: p.mode_of_payment,
				amount: p.amount,
				type: p.type,
			})),
			discount_amount: additionalDiscount.value || 0,
			apply_discount_on: 'Net Total',
			coupon_code: couponCode.value,
			is_pos: 1,
			update_stock: 1,
		}

		const result = await updateInvoiceResource.submit({ data: invoiceData })
		return result?.data || result
	}

	async function submitInvoice() {
		/**
		 * Single-step atomic submission — no draft is created first.
		 * All invoice data is sent in one request; the naming series number
		 * is allocated only when the backend calls insert(), so pre-insert
		 * validation failures produce no gap in the series.
		 */
		// Use toRaw() to ensure we get current, non-reactive values
		const rawItems = toRaw(invoiceItems.value)
		const rawPayments = toRaw(payments.value)
		const rawSalesTeam = toRaw(salesTeam.value)
		const rawFinanceLenderPayments = toRaw(financeLenderPayments.value)
		const rawAdvances = toRaw(invoiceAdvances.value)

		const invoiceData = {
			doctype: "Sales Invoice",
			pos_profile: posProfile.value,
			posa_pos_opening_shift: posOpeningShift.value,
			customer: customer.value?.name || customer.value,
			custom_is_this_tax_included_in_basic_rate: taxInclusive.value ? 1 : 0,
			items: rawItems.map((item) => ({
				item_code: item.item_code,
				item_name: item.item_name,
				qty: item.quantity,
				is_free_item: item.is_free_item ? 1 : 0,
				// Tax-inclusive: send gross amount (ERPNext extracts net via included_in_print_rate)
				// Tax-exclusive: send net amount (after discount, before tax)
				rate: taxInclusive.value
					? ((item.price_list_rate || item.rate) - (item.discount_amount || 0) / (item.quantity || 1))
					: (item.quantity > 0 ? item.amount / item.quantity : item.rate),
				price_list_rate: item.price_list_rate || item.rate,
				uom: item.uom,
				warehouse: item.warehouse,
				batch_no: item.batch_no,
				serial_no: item.serial_no,
				conversion_factor: item.conversion_factor || 1,
				discount_percentage: item.discount_percentage || 0,
				discount_amount: item.discount_amount || 0,
				posa_offers: item.posa_offers || null,
				custom_pos_offer_type: item.custom_pos_offer_type || null,
				posa_offer_applied: item.posa_offer_applied ? 1 : 0,
				pos_applied_pricing_rules: getItemPricingRules(item),
				custom_apply_pricing_rule: (
					item.posa_offer_applied || item.pricing_rules?.length > 0 ||
					item.promotion_qty > 0 || item.free_qty > 0
				) ? 1 : 0,
				custom_insurance_sr_no: item.custom_insurance_sr_no || null,
				custom_insurance_supplier: item.custom_insurance_supplier || null,
				custom_insurance_supplier_address: item.custom_insurance_supplier_address || null,
				custom_pre_order_id: item.custom_pre_order_id || null,
				allow_zero_valuation_rate: item.custom_insurance_sr_no ? 1 : 0,
			})),
			payments: rawPayments.map((p) => ({
				mode_of_payment: p.mode_of_payment,
				amount: p.amount,
				type: p.type,
			})),
			discount_amount: parseFloat(
				toRaw(discountLedger.value).reduce((sum, row) => sum + (row.discount || 0), 0).toFixed(2)
			),
			apply_discount_on: "Net Total",
			custom_discount_ledger: toRaw(discountLedger.value).map(row => ({
				discount_ledger: row.discount_ledger,
				actual_discount: row.actual_discount || 0,
				discount: row.discount || 0,
			})),
			coupon_code: couponCode.value,
			is_pos: 1,
			update_stock: 1,
			taxes_and_charges: currentTaxTemplate.value || null,
			remarks: remarks.value || null,
			change_amount: remainingAmount.value < 0 ? Math.abs(remainingAmount.value) : 0,
			idempotency_key: idempotencyKey.value || null,
		}

		if (rawSalesTeam && rawSalesTeam.length > 0) {
			invoiceData.sales_team = rawSalesTeam.map((member) => ({
				sales_person: member.sales_person,
				allocated_percentage: member.allocated_percentage || 0,
			}))
		}

		if (rawFinanceLenderPayments && rawFinanceLenderPayments.length > 0) {
			invoiceData.custom_finance_lender_payments = rawFinanceLenderPayments.map((row) => ({
				mode: row.mode,
				finance_lender: row.finance_lender,
				amount: row.amount,
				reference_no: row.reference_no || "",
			}))
		}

		if (rawAdvances && rawAdvances.length > 0) {
			invoiceData.advances = rawAdvances
				.filter(adv => (adv.allocated_amount || 0) > 0)
				.map(adv => ({
					reference_type: adv.reference_type,
					reference_name: adv.reference_name,
					reference_row: adv.reference_row || null,
					remarks: adv.remarks || "",
					advance_amount: adv.advance_amount,
					allocated_amount: adv.allocated_amount,
					ref_exchange_rate: adv.ref_exchange_rate || 1,
				}))
		}

		try {
			const result = await submitInvoiceResource.submit({ data: invoiceData })

			// Check if resource has error (frappe-ui pattern)
			if (submitInvoiceResource.error) {
				const resourceError = submitInvoiceResource.error
				console.error("Submit invoice resource error:", resourceError)
				const detailedError = new Error(resourceError.message || "Invoice submission failed")
				detailedError.exc_type = resourceError.exc_type
				detailedError._server_messages = resourceError._server_messages
				detailedError.httpStatus = resourceError.httpStatus
				detailedError.messages = resourceError.messages
				throw detailedError
			}

			resetInvoice()
			return result
		} catch (error) {
			console.error("Submit invoice error:", error)

			if (submitInvoiceResource.error) {
				const resourceError = submitInvoiceResource.error
				error.exc_type = resourceError.exc_type || error.exc_type
				error._server_messages = resourceError._server_messages
				error.httpStatus = resourceError.httpStatus
				error.messages = resourceError.messages
				error.exception = resourceError.exception
				error.data = resourceError.data
			}

			throw error
		}
	}

	/**
	 * Sets the default customer from POS Profile if available.
	 * This is called when resetting/clearing the cart to auto-select
	 * the default customer configured in the POS Profile.
	 */
	async function setDefaultCustomer() {
		// Reset to null first
		customer.value = null

		// Only fetch default customer if we have a POS Profile
		if (!posProfile.value) {
			return
		}

		try {
			const result = await getDefaultCustomerResource.submit({
				pos_profile: posProfile.value,
			})

			// Set the default customer if one is configured
			if (result && result.customer) {
				// Create customer object matching the structure from customer selection
				customer.value = {
					name: result.customer,
					customer_name: result.customer_name || result.customer,
					customer_group: result.customer_group,
					is_credit_customer: result.is_credit_customer || 0,
				}
			}
		} catch (error) {
			// Silently fail - default customer is optional
			console.log("No default customer set in POS Profile")
		}
	}

	/**
	 * Resets the invoice to a clean state.
	 * If a POS Profile is active and has a default customer, it will be pre-selected.
	 */
	function resetInvoice() {
		invoiceItems.value = []
		payments.value = []
		financeLenderPayments.value = []
		invoiceAdvances.value = []
		additionalDiscount.value = 0
		discountLedger.value = []
		couponCode.value = null
		remarks.value = null
		idempotencyKey.value = ''

		// Reset incremental cache
		_cachedSubtotal.value = 0
		_cachedTotalTax.value = 0
		_cachedTotalDiscount.value = 0
		_cachedTotalPaid.value = 0

		// Set default customer from POS Profile if available
		setDefaultCustomer()
	}

	/**
	 * Clears the cart and resets to default state.
	 * If a POS Profile is active and has a default customer, it will be pre-selected.
	 */
	async function clearCart() {
		// Return all serial numbers back to cache before clearing
		for (const item of invoiceItems.value) {
			if (item.has_serial_no && item.serial_no) {
				serialStore.returnSerials(item.item_code, item.serial_no)
			}
		}

		invoiceItems.value = []
		payments.value = []
		financeLenderPayments.value = []
		additionalDiscount.value = 0
		discountLedger.value = []
		couponCode.value = null
		remarks.value = null

		// Reset incremental cache
		_cachedSubtotal.value = 0
		_cachedTotalTax.value = 0
		_cachedTotalDiscount.value = 0
		_cachedTotalPaid.value = 0

		// Set default customer from POS Profile if available
		setDefaultCustomer()

		// Cleanup old draft invoices (older than 15 minutes) in background
		// Skip if offline to avoid network errors
		if (!isOffline()) {
			try {
				await cleanupDraftsResource.submit({
					pos_profile: posProfile.value,
					max_age_hours: 0.25,
				})
			} catch (error) {
				// Silent fail - don't block cart clearing
				console.warn("Failed to cleanup old drafts:", error)
			}
		}
	}

	// Track current tax template and inter-state status
	const currentTaxTemplate = ref(null)
	const isInterState = ref(false)

	async function loadTaxRules(profileName, posSettings = null, customerName = null) {
		/**
		 * Load tax rules from POS Profile and tax inclusive setting from POS Settings.
		 * If customerName is provided, determines correct tax template based on
		 * customer's GST state (CGST+SGST for intra-state, IGST for inter-state).
		 */
		try {
			const customerParam = customerName || (customer.value?.name || customer.value)
			console.log('[loadTaxRules] Calling API with:', { pos_profile: profileName, customer: customerParam })

			const result = await getTaxesResource.submit({
				pos_profile: profileName,
				customer: customerParam
			})

			console.log('[loadTaxRules] API response:', result)

			// Handle new response format with taxes, tax_template, is_inter_state
			const data = result?.data || result || {}
			if (Array.isArray(data)) {
				// Legacy format - array of taxes
				taxRules.value = data
				currentTaxTemplate.value = null
				isInterState.value = false
			} else {
				// New format with tax template info
				taxRules.value = data.taxes || []
				currentTaxTemplate.value = data.tax_template || null
				isInterState.value = data.is_inter_state || false
			}

			console.log('[loadTaxRules] Parsed:', {
				taxRules: taxRules.value,
				currentTaxTemplate: currentTaxTemplate.value,
				isInterState: isInterState.value
			})

			// Load tax inclusive setting from POS Settings if provided
			if (posSettings && posSettings.tax_inclusive !== undefined) {
				taxInclusive.value = posSettings.tax_inclusive || false
			}

			// Recalculate all items with new tax rules and tax inclusive setting
			invoiceItems.value.forEach((item) => recalculateItem(item))

			// Rebuild cache after bulk operation
			rebuildIncrementalCache()

			return taxRules.value
		} catch (error) {
			console.error("Error loading tax rules:", error)
			taxRules.value = []
			return []
		}
	}

	async function updateTaxesForCustomer(customerName) {
		/**
		 * Update tax rules when customer changes (for GST state determination).
		 * Call this when customer is selected/changed in POS.
		 */
		if (!posProfile.value) return

		await loadTaxRules(posProfile.value, null, customerName)
	}

	function setTaxInclusive(value) {
		/**
		 * Set tax inclusive mode and recalculate all items
		 */
		taxInclusive.value = value

		// Recalculate all items with new tax inclusive setting
		invoiceItems.value.forEach((item) => recalculateItem(item))

		// Rebuild cache after bulk operation
		rebuildIncrementalCache()
	}

	async function preloadFinanceLenders() {
		/**
		 * Preload finance lender options for the current POS Profile.
		 * Called when POS profile is selected to avoid latency when
		 * opening the payment dialog's finance lender dropdown.
		 */
		if (!posProfile.value) return

		try {
			await getFinanceLendersResource.submit({
				pos_profile: posProfile.value,
			})
		} catch (error) {
			console.error("Error preloading finance lenders:", error)
		}
	}

	return {
		// State
		invoiceItems,
		customer,
		payments,
		salesTeam,
		financeLenderPayments,
		financeLenderOptions,
		invoiceAdvances,
		posProfile,
		posOpeningShift,
		additionalDiscount,
		discountLedger,
		couponCode,
		taxRules,
		taxInclusive,
		remarks,
		idempotencyKey,
		currentTaxTemplate,
		isInterState,

		// Computed
		subtotal,
		totalTax,
		totalDiscount,
		grandTotal,
		totalPaid,
		remainingAmount,
		canSubmit,

		// Actions
		addItem,
		removeItem,
		updateItemQuantity,
		updateItemRate,
		updateItemDiscount,
		calculateDiscountAmount,
		applyDiscount,
		removeDiscount,
		addPayment,
		removePayment,
		updatePayment,
		validateStock,
		saveDraft,
		submitInvoice,
		resetInvoice,
		clearCart,
		setDefaultCustomer,
		loadTaxRules,
		updateTaxesForCustomer,
		setTaxInclusive,
		preloadFinanceLenders,
		recalculateItem,
		rebuildIncrementalCache,

		// Resources
		updateInvoiceResource,
		submitInvoiceResource,
		validateCartItemsResource,
		applyOffersResource,
		getItemDetailsResource,
		getTaxesResource,
		getFinanceLendersResource,
	}
}
