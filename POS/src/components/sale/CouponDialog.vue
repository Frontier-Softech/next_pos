<template>
	<Dialog v-model="show" :options="{ title: __('Apply'), size: 'md' }">
		<template #body-content>
			<div class="flex flex-col gap-4">
				<!-- Info Banner -->
				<div class="bg-blue-50 border border-blue-200 rounded-lg p-3">
					<div class="flex items-start gap-2">
						<svg class="w-5 h-5 text-blue-600 flex-shrink-0 mt-0.5" fill="currentColor" viewBox="0 0 20 20">
							<path fill-rule="evenodd"
								d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z"
								clip-rule="evenodd" />
						</svg>
						<div class="flex-1">
							<p class="text-xs font-medium text-blue-900">{{ __('Have a coupon code?') }}</p>
							<p class="text-xs text-blue-700 mt-0.5">{{ __('Enter your promotional or gift card code below') }}</p>
						</div>
					</div>
				</div>

				<!-- Coupon Code Input -->
				<div v-if="!appliedDiscount">
					<label class="block text-sm font-medium text-gray-700 mb-2 text-start">
						{{ __('Coupon Code') }}
					</label>
					<div class="flex gap-2">
						<Input v-model="couponCode" type="text" :placeholder="__('ENTER-CODE-HERE')" class="flex-1 uppercase"
							@keyup.enter="applyCoupon" :disabled="applying" />
						<Button @click="applyCoupon" :loading="applying" theme="blue" variant="solid" class="flex-shrink-0">
							<svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
									d="M5 13l4 4L19 7" />
							</svg>
						</Button>
					</div>
					<p class="text-xs text-gray-500 mt-1">{{ __('Code is case-insensitive') }}</p>
				</div>

				<!-- Available Coupons, grouped by what they apply to -->
				<div v-if="usableCoupons.length > 0 && !appliedDiscount">
					<label class="block text-sm font-medium text-gray-700 mb-2 text-start">
						<div class="flex items-center gap-2">
							<svg class="w-4 h-4 text-purple-600" fill="currentColor" viewBox="0 0 20 20">
								<path d="M4 4a2 2 0 00-2 2v1h16V6a2 2 0 00-2-2H4z" />
								<path fill-rule="evenodd"
									d="M18 9H2v5a2 2 0 002 2h12a2 2 0 002-2V9zM4 13a1 1 0 011-1h1a1 1 0 110 2H5a1 1 0 01-1-1zm5-1a1 1 0 100 2h1a1 1 0 100-2H9z"
									clip-rule="evenodd" />
							</svg>
							<span>{{ __('Available Coupons ({0})', [usableCoupons.length]) }}</span>
						</div>
					</label>
					<div class="flex flex-col gap-3 max-h-72 overflow-y-auto pe-1">
						<div v-for="group in couponGroups" :key="group.label">
							<p class="text-xs font-semibold mb-1.5 text-start text-purple-800">
								{{ group.label }} - {{ group.coupons.length === 1 ? __('1 Coupon') : __('{0} Coupons', [group.coupons.length]) }}
							</p>
							<div class="flex flex-col gap-2">
								<div v-for="card in group.coupons" :key="card.coupon_code" @click="applyGiftCard(card)"
									class="rounded-lg p-3 cursor-pointer transition-all border bg-gradient-to-r from-purple-50 to-pink-50 border-purple-200 hover:shadow-md hover:border-purple-400">
									<div class="flex items-center justify-between gap-2">
										<div class="flex-1 min-w-0 text-start">
											<div class="flex items-center gap-2 flex-wrap">
												<h4 class="text-sm font-bold text-gray-900">{{ card.discount_text || __('Coupon') }}</h4>
												<span v-if="card.coupon_type === 'Gift Card'"
													class="text-[10px] font-bold text-purple-700 bg-purple-100 rounded px-1.5 py-0.5">
													{{ __('Gift Card') }}
												</span>
											</div>
											<p class="text-xs text-gray-600 truncate">
												<span v-if="card.discount > 0">{{ __('You save {0}', [formatCurrency(card.discount)]) }}</span>
												<span v-if="card.discount > 0 && card.valid_upto"> · </span>
												<span v-if="card.valid_upto">{{ __('Valid till {0}', [card.valid_upto]) }}</span>
											</p>
										</div>
										<svg class="w-5 h-5 text-purple-600 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20">
											<path fill-rule="evenodd"
												d="M7.293 14.707a1 1 0 010-1.414L10.586 10 7.293 6.707a1 1 0 011.414-1.414l4 4a1 1 0 010 1.414l-4 4a1 1 0 01-1.414 0z"
												clip-rule="evenodd" />
										</svg>
									</div>
								</div>
							</div>
						</div>
					</div>
				</div>

				<!-- Applied Coupon Preview -->
				<div v-if="appliedDiscount" class="bg-green-50 border-2 border-green-500 rounded-lg p-4">
					<div class="flex items-center gap-2 mb-3">
						<div class="w-8 h-8 bg-green-100 rounded-full flex items-center justify-center">
							<svg class="w-5 h-5 text-green-600" fill="currentColor" viewBox="0 0 20 20">
								<path fill-rule="evenodd"
									d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
									clip-rule="evenodd" />
							</svg>
						</div>
						<h4 class="text-sm font-bold text-green-900">
							{{ __('Coupon Applied Successfully!') }}
						</h4>
					</div>
					<div class="bg-white rounded-lg p-3">
						<div class="flex justify-between items-center mb-2">
							<span class="text-xs text-gray-600">{{ __('Coupon') }}</span>
							<span class="text-sm font-bold text-gray-900">{{ appliedDiscount.label || appliedDiscount.code }}</span>
						</div>
						<div class="flex justify-between items-center">
							<span class="text-xs text-gray-600">{{ __('Discount Amount') }}</span>
							<span class="text-lg font-bold text-green-600">
								-{{ formatCurrency(appliedDiscount.amount) }}
							</span>
						</div>
					</div>
				</div>

				<!-- Error Message -->
				<div v-if="errorMessage" class="bg-red-50 border border-red-200 rounded-lg p-3">
					<div class="flex items-start gap-2">
						<svg class="w-5 h-5 text-red-600 flex-shrink-0 mt-0.5" fill="currentColor" viewBox="0 0 20 20">
							<path fill-rule="evenodd"
								d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z"
								clip-rule="evenodd" />
						</svg>
						<p class="text-xs text-red-800">{{ errorMessage }}</p>
					</div>
				</div>
			</div>
		</template>
		<template #actions>
			<div class="flex justify-between items-center w-full gap-2">
				<Button v-if="appliedDiscount" variant="subtle" theme="red" @click="removeDiscount" class="flex-shrink-0">
					<template #prefix>
						<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
								d="M6 18L18 6M6 6l12 12" />
						</svg>
					</template>
					{{ __('Remove') }}
				</Button>
				<div class="flex gap-2 ms-auto">
					<Button variant="subtle" @click="show = false">
						{{ __('Close') }}
					</Button>
				</div>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { formatCurrency as formatCurrencyUtil } from "@/utils/currency"
import { Button, Dialog, Input, createResource } from "frappe-ui"
import { computed, ref, watch } from "vue"
import { useInvoice } from "@/composables/useInvoice"
import { useToast } from "@/composables/useToast"

// Get calculateDiscountAmount helper from composable
const { calculateDiscountAmount } = useInvoice()
const { showSuccess, showError, showWarning } = useToast()

const props = defineProps({
	modelValue: Boolean,
	subtotal: {
		type: Number,
		required: true,
		note: __("Cart subtotal BEFORE tax - used for discount calculations"),
	},
	items: Array,
	posProfile: String,
	customer: String,
	company: String,
	currency: {
		type: String,
		default: "USD",
	},
	appliedCoupon: {
		type: Object,
		default: null,
	},
})

const emit = defineEmits([
	"update:modelValue",
	"discount-applied",
	"discount-removed",
])

const show = ref(props.modelValue)
const couponCode = ref("")
const giftCards = ref([])
const appliedDiscount = ref(null)
const applying = ref(false)
const errorMessage = ref("")

// Resource to load gift cards
const giftCardsResource = createResource({
	url: "pos_next.api.offers.get_available_coupons",
	makeParams() {
		return {
			customer: props.customer,
			company: props.company,
			pos_profile: props.posProfile,
			items: JSON.stringify(
				(props.items || []).map((i) => ({
					item_code: i.item_code,
					quantity: i.quantity,
					price_list_rate: i.price_list_rate,
					rate: i.rate,
					is_free_item: i.is_free_item,
				})),
			),
		}
	},
	auto: false,
	onSuccess(data) {
		giftCards.value = data?.message || data || []
	},
})

// Only coupons that apply to the items currently in the cart
const usableCoupons = computed(() =>
	(props.items || []).length ? giftCards.value.filter((c) => c.eligible === true) : [],
)

// Group coupons by what they apply to (item / item group / brand)
const couponGroups = computed(() => {
	const groups = new Map()
	for (const card of usableCoupons.value) {
		const label = card.applies_to || __("Whole Bill")
		if (!groups.has(label)) groups.set(label, { label, coupons: [] })
		groups.get(label).coupons.push(card)
	}
	return [...groups.values()]
})

// Resource to validate coupon
const couponResource = createResource({
	url: "pos_next.api.offers.validate_coupon",
	makeParams() {
		return {
			coupon_code: couponCode.value,
			customer: props.customer,
			company: props.company,
			subtotal: props.subtotal,
			// Cart lines let the server work out item/group-specific ERPNext coupons
			items: JSON.stringify(
				(props.items || []).map((i) => ({
					item_code: i.item_code,
					quantity: i.quantity,
					rate: i.rate,
					price_list_rate: i.price_list_rate,
					// Pre-coupon line discount (coupon is recalculated from the selling price)
					discount_amount: i._couponOriginal ? i._couponOriginal.discount_amount : i.discount_amount,
					is_free_item: i.is_free_item,
				})),
			),
		}
	},
	auto: false,
})

watch(
	() => props.modelValue,
	(val) => {
		show.value = val
		if (val) {
			giftCards.value = []
			loadGiftCards()
			errorMessage.value = ""
			couponCode.value = ""
			// Sync with external state
			appliedDiscount.value = props.appliedCoupon
		}
	},
)

watch(show, (val) => {
	emit("update:modelValue", val)
})

// Watch for external coupon removal
watch(
	() => props.appliedCoupon,
	(val) => {
		appliedDiscount.value = val
	},
)

async function loadGiftCards() {
	if (!props.customer || !props.company) return
	try {
		await giftCardsResource.reload()
	} catch (error) {
		console.error("Error loading gift cards:", error)
	}
}

function applyGiftCard(card) {
	couponCode.value = card.coupon_code
	applyCoupon()
}

async function applyCoupon() {
	if (!couponCode.value.trim()) {
		errorMessage.value = __("Please enter a coupon code")
		return
	}

	applying.value = true
	errorMessage.value = ""

	try {
		await couponResource.reload()
		// Frappe wraps response in { message: {...} }
		const result = couponResource.data?.message || couponResource.data

		// Handle if result is the actual response object
		const validationData = typeof result === 'object' && result.valid !== undefined ? result : couponResource.data

		if (!validationData || !validationData.valid) {
			errorMessage.value =
				validationData?.message || __("The coupon code you entered is not valid")
			showError(errorMessage.value)
			return
		}

		const coupon = validationData.coupon

		// ERPNext Coupon Code: discount is applied on the eligible item lines
		if (coupon.mode === "item") {
			const label = [coupon.applies_to, coupon.discount_text].filter(Boolean).join(" - ")
			appliedDiscount.value = {
				name: label || __("Coupon"),
				label: label,
				code: coupon.coupon_code,
				mode: "item",
				percentage: coupon.rate_or_discount === "Discount Percentage" ? coupon.rule_discount_percentage : 0,
				amount: coupon.calculated_discount,
				type: "Item",
				coupon: coupon,
				pricing_rule: coupon.pricing_rule,
				item_discounts: coupon.item_discounts || [],
			}
			emit("discount-applied", appliedDiscount.value)
			errorMessage.value = ""
			return
		}

		// Check minimum amount (on subtotal before tax)
		if (coupon.min_amount && props.subtotal < coupon.min_amount) {
			errorMessage.value = __('This coupon requires a minimum purchase of ', [formatCurrency(coupon.min_amount)])
			showWarning(errorMessage.value)
			return
		}

		// Calculate discount on subtotal (before tax) using centralized helper
		// Transform server coupon format to discount object format
		const discountObj = {
			percentage: coupon.discount_type === "Percentage" ? coupon.discount_percentage : 0,
			amount: coupon.discount_type === "Amount" ? coupon.discount_amount : 0,
		}

		let discountAmount = calculateDiscountAmount(discountObj, props.subtotal)

		// Apply maximum discount limit if specified
		if (coupon.max_amount && discountAmount > coupon.max_amount) {
			discountAmount = coupon.max_amount
		}

		// Clamp discount to subtotal to prevent negative totals
		discountAmount = Math.min(discountAmount, props.subtotal)

		appliedDiscount.value = {
			name: coupon.coupon_name || coupon.coupon_code,
			code: couponCode.value.toUpperCase(),
			percentage: coupon.discount_percentage || 0,
			amount: discountAmount,
			type: coupon.discount_type,
			coupon: coupon,
			apply_on: coupon.apply_on,
		}

		emit("discount-applied", appliedDiscount.value)

		showSuccess(__('{0} applied successfully', [couponCode.value.toUpperCase()]))

		errorMessage.value = ""
	} catch (error) {
		console.error("Error applying coupon:", error)
		errorMessage.value = __("Failed to apply coupon. Please try again.")
		showError(errorMessage.value)
	} finally {
		applying.value = false
	}
}

function removeDiscount() {
	appliedDiscount.value = null
	emit("discount-removed")
	showSuccess(__("Discount has been removed"))
}

function formatCurrency(amount) {
	return formatCurrencyUtil(Number.parseFloat(amount || 0), props.currency)
}
</script>
