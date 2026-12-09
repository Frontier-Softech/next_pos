<template>
	<Dialog v-model="show" :options="{ title: __('Complete Payment'), size: '4xl' }">
		<template #body-content>
			<div class="flex flex-col gap-4">
				<!-- INFORMATION SECTION (TOP) -->

				<!-- Payment Summary Card -->
				<div class="bg-gradient-to-br from-blue-50 to-indigo-50 rounded-xl p-4 border border-blue-100">
					<div class="flex justify-between items-start mb-3">
						<div>
							<div class="text-start text-xs font-medium text-gray-600 mb-1">{{ __('Total Amount') }}</div>
							<div class="text-start text-3xl font-bold text-gray-900">
								{{ formatCurrency(grandTotal) }}
							</div>
						</div>
						<div class="text-end">
							<div v-if="remainingAmount > 0" class="mb-2">
								<div class="text-start text-xs font-medium text-orange-600 mb-1">{{ __('Remaining') }}</div>
								<div class="text-start text-xl font-bold text-orange-600">
									{{ formatCurrency(remainingAmount) }}
								</div>
							</div>
							<div v-if="changeAmount > 0">
								<div class="text-start text-xs font-medium text-green-600 mb-1">{{ __('Change') }}</div>
								<div class="text-start text-xl font-bold text-green-600">
									{{ formatCurrency(changeAmount) }}
								</div>
							</div>
							<div v-if="totalPaid >= grandTotal && changeAmount === 0" class="flex items-center text-green-600">
								<svg class="w-5 h-5 me-1" fill="currentColor" viewBox="0 0 20 20">
									<path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/>
								</svg>
								<span class="text-start text-xs font-semibold">{{ __('Paid in Full') }}</span>
							</div>
						</div>
					</div>

					<!-- Progress Bar -->
					<div class="w-full bg-white rounded-full h-2.5 overflow-hidden shadow-inner">
						<div
							:class="[
								'h-full transition-all duration-300',
								totalPaid >= grandTotal ? 'bg-green-500' : 'bg-blue-500'
							]"
							:style="{ width: `${grandTotal > 0 ? Math.min((totalPaid / grandTotal) * 100, 100) : 0}%` }"
						></div>
					</div>
					<div class="text-start text-xs text-gray-600 mt-1">
						{{ __('{0} paid of {1}', [formatCurrency(totalPaid), formatCurrency(grandTotal)]) }}
					</div>
				</div>

				<!-- Customer Credit Display -->
				<div
					v-if="allowCreditSale"
					:class="[
						'rounded-lg p-3 border-2',
						totalAvailableCredit > 0
							? 'bg-gradient-to-br from-emerald-50 to-green-50 border-emerald-200'
							: totalAvailableCredit < 0
							? 'bg-gradient-to-br from-red-50 to-rose-50 border-red-300'
							: 'bg-gradient-to-br from-gray-50 to-slate-50 border-gray-200'
					]"
				>
					<div class="flex items-center justify-between">
						<div class="flex items-center gap-2">
							<div
								:class="[
									'w-8 h-8 rounded-full flex items-center justify-center',
									totalAvailableCredit > 0
										? 'bg-emerald-200'
										: totalAvailableCredit < 0
										? 'bg-red-200'
										: 'bg-gray-200'
								]"
							>
								<svg
									:class="[
										'w-5 h-5',
										totalAvailableCredit > 0
											? 'text-emerald-700'
											: totalAvailableCredit < 0
											? 'text-red-700'
											: 'text-gray-700'
									]"
									fill="none"
									stroke="currentColor"
									viewBox="0 0 24 24"
								>
									<path
										v-if="totalAvailableCredit >= 0"
										stroke-linecap="round"
										stroke-linejoin="round"
										stroke-width="2"
										d="M17 9V7a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2m2 4h10a2 2 0 002-2v-6a2 2 0 00-2-2H9a2 2 0 00-2 2v6a2 2 0 002 2zm7-5a2 2 0 11-4 0 2 2 0 014 0z"
									/>
									<path
										v-else
										stroke-linecap="round"
										stroke-linejoin="round"
										stroke-width="2"
										d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
									/>
								</svg>
							</div>
							<div>
								<div class="text-start text-xs font-semibold text-gray-800">
									{{ totalAvailableCredit >= 0 ? __('Customer Credit Available') : __('Customer Outstanding Balance') }}
								</div>
								<div v-if="totalAvailableCredit > 0" class="text-start text-xs text-emerald-700">
									{{ __('Credit can be applied to invoice') }}
								</div>
								<div v-else-if="totalAvailableCredit < 0" class="text-start text-xs text-red-700">
									{{ __('Amount owed by customer') }}
								</div>
								<div v-else class="text-start text-xs text-gray-600">
									{{ __('No outstanding balance') }}
								</div>
							</div>
						</div>
						<div class="text-end">
							<div
								:class="[
									'text-start text-xs font-medium',
									totalAvailableCredit > 0
										? 'text-emerald-700'
										: totalAvailableCredit < 0
										? 'text-red-700'
										: 'text-gray-700'
								]"
							>
								{{ totalAvailableCredit >= 0 ? __('Available') : __('Outstanding') }}
							</div>
							<div
								:class="[
									'text-start text-2xl font-bold',
									totalAvailableCredit > 0
										? 'text-emerald-700'
										: totalAvailableCredit < 0
										? 'text-red-700'
										: 'text-gray-700'
								]"
							>
								{{ formatCurrency(Math.abs(totalAvailableCredit)) }}
							</div>
						</div>
					</div>
				</div>

					<!-- Discount Ledger Section -->
				<div v-if="settingsStore.allowAdditionalDiscount" class="bg-gradient-to-r from-orange-50 to-red-50 border border-orange-300 rounded-lg p-2">
					<div class="flex items-center justify-between mb-2">
						<span class="text-[11px] font-bold text-orange-900">{{ __('Discount Ledger') }}</span>
						<div class="flex items-center gap-2">
							<span v-if="discountLedgerTotal > 0" class="text-[10px] font-bold text-red-600 bg-red-100 px-1.5 py-0.5 rounded">
								-{{ formatCurrency(discountLedgerTotal) }}
							</span>
							<button
								@click="addDiscountLedgerRow"
								class="inline-flex items-center gap-1 px-2 py-1 text-[11px] font-medium rounded bg-orange-100 text-orange-700 hover:bg-orange-200 transition-colors"
							>
								+ {{ __('Add Row') }}
							</button>
						</div>
					</div>
					<div v-if="discountLedgerRows.length > 0" class="space-y-1.5">
						<div
							v-for="(row, index) in discountLedgerRows"
							:key="index"
							class="bg-white border border-orange-200 rounded p-1.5 grid grid-cols-[1fr_90px_80px_24px] gap-1.5 items-center"
						>
							<!-- Account Search -->
							<div class="relative">
								<input
									v-model="row.discount_ledger_search"
									type="text"
									:placeholder="__('Search account...')"
									class="w-full px-2 py-1.5 text-[11px] border border-orange-200 rounded focus:outline-none focus:ring-1 focus:ring-orange-400 bg-white"
									@focus="showDiscountAccountDropdown(index)"
									@input="searchDiscountAccount(index)"
									@blur="hideDiscountAccountDropdown(index)"
								/>
								<div v-if="row.discount_ledger && !row.showDropdown" class="absolute inset-0 flex items-center">
									<div class="flex items-center gap-1 mx-1 px-2 py-0.5 bg-orange-100 text-orange-700 rounded text-[11px] flex-1 min-w-0">
										<span class="truncate">{{ row.discount_ledger }}</span>
										<button @click.stop="clearDiscountAccount(index)" class="flex-shrink-0 text-orange-400 hover:text-orange-700">
											<svg class="w-3 h-3" fill="currentColor" viewBox="0 0 20 20">
												<path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd"/>
											</svg>
										</button>
									</div>
								</div>
								<div
									v-if="row.showDropdown && row.accountOptions.length > 0"
									class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl max-h-40 overflow-y-auto"
								>
									<div
										v-for="option in row.accountOptions"
										:key="option.name"
										@mousedown.prevent="selectDiscountAccount(index, option)"
										class="px-2 py-1.5 cursor-pointer hover:bg-orange-50 border-b border-gray-100 last:border-b-0"
									>
										<div class="text-[11px] font-medium text-gray-900">{{ option.name }}</div>
									</div>
								</div>
								<div
									v-if="row.showDropdown && row.accountOptions.length === 0 && row.discount_ledger_search"
									class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl p-2"
								>
									<div class="text-[11px] text-gray-500 text-center">{{ __('No results') }}</div>
								</div>
							</div>
							<!-- Actual Discount -->
							<div class="relative">
								<span class="absolute start-1.5 top-1/2 -translate-y-1/2 text-gray-400 text-[10px]">{{ currencySymbol }}</span>
								<input
									v-model.number="row.actual_discount"
									type="number"
									min="0"
									step="0.01"
									placeholder="0.00"
									class="w-full ps-5 pe-1 py-1.5 text-[11px] border border-orange-200 rounded focus:outline-none focus:ring-1 focus:ring-orange-400 bg-white text-end"
									@input="handleActualDiscountChange(index)"
								/>
							</div>
							<!-- Discount (read-only = actual_discount / 1.18) -->
							<div class="relative">
								<span class="absolute start-1.5 top-1/2 -translate-y-1/2 text-gray-400 text-[10px]">{{ currencySymbol }}</span>
								<input
									:value="row.discount"
									type="number"
									readonly
									placeholder="0.00"
									class="w-full ps-5 pe-1 py-1.5 text-[11px] border border-orange-200 rounded bg-gray-50 text-end text-gray-500 cursor-not-allowed"
								/>
							</div>
							<!-- Delete -->
							<button
								@click="removeDiscountLedgerRow(index)"
								class="p-0.5 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded transition-colors"
							>
								<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
								</svg>
							</button>
						</div>
					</div>
					<div v-else class="text-[11px] text-orange-600 text-center py-1 opacity-70">
						{{ __('Click Add Row to add a discount entry') }}
					</div>
				</div>

				<!-- Advance Payments Section -->
				<div class="text-start mb-3">
					<div class="flex items-center justify-between mb-3">
						<h3 class="text-sm font-semibold text-gray-700 flex items-center gap-2">
							<svg class="w-4 h-4 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>
							</svg>
							{{ __('Advance Payments') }}
							<span v-if="advancesTotal > 0" class="text-xs font-bold text-green-600 bg-green-100 px-2 py-0.5 rounded">
								{{ formatCurrency(advancesTotal) }}
							</span>
						</h3>
						<button
							@click="fetchAdvances"
							:disabled="loadingAdvances || !customer"
							:class="[
								'inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-all',
								loadingAdvances || !customer
									? 'bg-gray-100 text-gray-400 cursor-not-allowed'
									: 'bg-green-50 text-green-700 hover:bg-green-100 active:bg-green-200'
							]"
						>
							<svg v-if="loadingAdvances" class="w-3.5 h-3.5 animate-spin" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/>
							</svg>
							<span>{{ __('Get Advances') }}</span>
						</button>
					</div>

					<!-- Loading State -->
					<div v-if="loadingAdvances" class="flex items-center justify-center py-4 bg-gray-50 rounded-lg">
						<div class="animate-spin rounded-full h-6 w-6 border-b-2 border-green-500"></div>
						<span class="ms-2 text-sm text-gray-500">{{ __('Loading advances...') }}</span>
					</div>

					<!-- Advances List -->
					<div v-else class="space-y-2">
						<!-- No Advances -->
						<div v-if="advances.length === 0" class="text-center py-4 bg-gray-50 border border-dashed border-gray-200 rounded-lg">
							<p class="text-xs text-gray-500">{{ __('Click "Get Advances" to fetch available advance payments') }}</p>
						</div>

						<!-- Advance Rows -->
						<div
							v-for="(advance, index) in advances"
							:key="advance.reference_name"
							class="bg-gray-50 border border-gray-200 rounded-lg p-3"
						>
							<div class="flex items-start justify-between gap-3">
								<!-- Advance Info -->
								<div class="flex-1 min-w-0">
									<div class="flex items-center gap-2 mb-1">
										<span class="text-xs font-semibold text-gray-900">{{ advance.reference_name }}</span>
										<span class="text-[10px] px-1.5 py-0.5 bg-green-100 text-green-700 rounded">{{ advance.reference_type }}</span>
									</div>
									<div class="text-[11px] text-gray-500">
										<span v-if="advance.remarks">{{ advance.remarks }}</span>
										<span v-if="advance.posting_date" class="ms-2">{{ advance.posting_date }}</span>
									</div>
									<div class="text-xs font-medium text-green-600 mt-1">
										{{ __('Available') }}: {{ formatCurrency(advance.advance_amount) }}
									</div>
								</div>

								<!-- Allocation Input -->
								<div class="flex items-center gap-2">
									<div class="relative">
										<span class="absolute left-2 top-1/2 -translate-y-1/2 text-gray-400 text-xs">{{ currencySymbol }}</span>
										<input
											v-model.number="advance.allocated_amount"
											type="number"
											step="0.01"
											min="0"
											:max="advance.advance_amount"
											placeholder="0.00"
											class="w-28 ps-6 pe-2 py-1.5 text-xs font-semibold border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-green-500 focus:border-transparent bg-white text-end"
											@input="validateAdvanceAllocation(index)"
										/>
									</div>
									<!-- Quick Fill Button -->
									<button
										@click="fillAdvanceAmount(index)"
										class="p-1.5 text-green-600 hover:text-green-700 hover:bg-green-50 rounded transition-all"
										:title="__('Use full amount')"
									>
										<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
											<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/>
										</svg>
									</button>
								</div>
							</div>
						</div>

						<!-- Total Summary -->
						<div v-if="advances.length > 0 && advancesTotal > 0" class="bg-green-50 border border-green-200 rounded-lg p-3 mt-2">
							<div class="flex items-center justify-between">
								<span class="text-sm font-semibold text-gray-700">{{ __('Total Advances Applied') }}</span>
								<span class="text-lg font-bold text-green-600">{{ formatCurrency(advancesTotal) }}</span>
							</div>
						</div>
					</div>
				</div>

				<!-- Finance Lender Payments Section -->
				<div class="text-start mb-3">
					<div class="flex items-center justify-between mb-3">
						<h3 class="text-sm font-semibold text-gray-700 flex items-center gap-2">
							<svg class="w-4 h-4 text-purple-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 9V7a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2m2 4h10a2 2 0 002-2v-6a2 2 0 00-2-2H9a2 2 0 00-2 2v6a2 2 0 002 2zm7-5a2 2 0 11-4 0 2 2 0 014 0z"/>
							</svg>
							{{ __('Finance Lender Payments') }}
						</h3>
						<button
							@click="addFinanceLenderRow"
							:disabled="remainingAmount === 0"
							:class="[
								'inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-all',
								remainingAmount === 0
									? 'bg-gray-100 text-gray-400 cursor-not-allowed'
									: 'bg-purple-50 text-purple-700 hover:bg-purple-100 active:bg-purple-200'
							]"
						>
							<span>{{ __('Add Another') }}</span>
						</button>
					</div>

					<!-- Loading State -->
					<div v-if="loadingFinanceLenders" class="flex items-center justify-center py-4 bg-gray-50 rounded-lg">
						<div class="animate-spin rounded-full h-6 w-6 border-b-2 border-purple-500"></div>
						<span class="ms-2 text-sm text-gray-500">{{ __('Loading...') }}</span>
					</div>

					<!-- Finance Lender Payment Rows -->
					<div v-else class="space-y-2">
						<!-- Payment Entry Rows - Responsive layout -->
						<div
							v-for="(row, index) in financeLenderPayments"
							:key="index"
							class="bg-gray-50 border border-gray-200 rounded-lg p-2"
						>
							<!-- Mobile Layout (stacked) -->
							<div class="flex flex-col gap-2 sm:hidden">
								<!-- Row 1: Mode + Finance Lender -->
								<div class="flex items-center gap-2">
									<select
										v-model="row.mode"
										@change="handleModeChange(index)"
										class="w-24 flex-shrink-0 px-2 py-2 text-xs border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white"
									>
										<option value="Customer">{{ __('Customer') }}</option>
										<option value="Account">{{ __('Account') }}</option>
									</select>
									<div class="relative flex-1 min-w-0">
										<input
											v-model="row.finance_lender_search"
											type="text"
											:placeholder="row.mode === 'Account' ? __('Search account...') : row.mode === 'Customer' ? __('Search customer...') : __('Select mode')"
											:disabled="!row.mode"
											class="w-full px-2 py-2 text-xs border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white disabled:bg-gray-100 disabled:cursor-not-allowed"
											@focus="showLenderDropdown(index)"
											@input="onLenderInput(index)"
											@blur="resolveTypedLender(index)"
											@keydown="handleLenderKeydown(index, $event)"
										/>
										<div v-if="row.finance_lender && !row.showDropdown" class="absolute inset-0 flex items-center">
											<div class="flex items-center gap-1 mx-1 px-2 py-0.5 bg-purple-100 text-purple-700 rounded text-xs flex-1 min-w-0">
												<span class="truncate">{{ row.finance_lender }}</span>
												<button
													@click.stop="clearFinanceLender(index)"
													class="flex-shrink-0 text-purple-500 hover:text-purple-700"
												>
													<svg class="w-3 h-3" fill="currentColor" viewBox="0 0 20 20">
														<path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd"/>
													</svg>
												</button>
											</div>
										</div>
										<div
											v-if="row.showDropdown && row.lenderOptions.length > 0"
											:data-lender-dropdown="index"
											class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl max-h-40 overflow-y-auto"
										>
											<div
												v-for="(option, optIndex) in row.lenderOptions"
												:key="option.name"
												data-lender-item
												@click="selectFinanceLender(index, option)"
												:class="['px-3 py-2 cursor-pointer border-b border-gray-100 last:border-b-0 transition-colors', optIndex === row.highlightedIndex ? 'bg-purple-100' : 'hover:bg-purple-50']"
											>
												<div class="font-medium text-xs text-gray-900">{{ option.name }}</div>
												<div v-if="option.label" class="text-[10px] text-gray-500">{{ option.label }}</div>
											</div>
										</div>
										<div
											v-if="row.showDropdown && row.lenderOptions.length === 0 && row.finance_lender_search"
											class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl p-2"
										>
											<div class="text-xs text-gray-500 text-center">{{ __('No results') }}</div>
										</div>
									</div>
								</div>
								<!-- Row 2: Amount + Ref No + Delete -->
								<div class="flex items-center gap-2">
									<div class="relative flex-1">
										<span class="absolute left-2 top-1/2 -translate-y-1/2 text-gray-400 text-xs">{{ currencySymbol }}</span>
										<input
											v-model.number="row.amount"
											type="number"
											step="0.01"
											min="0"
											placeholder="0.00"
											class="w-full ps-6 pe-2 py-2 text-xs font-semibold border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white text-end"
											@input="recalculateFinanceLenderTotals"
										/>
									</div>
									<div class="relative flex-1">
										<input
											v-model="row.reference_no"
											type="text"
											:placeholder="__('Ref No. *')"
											required
											:class="[
												'w-full px-2 py-2 text-xs border rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white',
												!row.reference_no && row.amount > 0 ? 'border-red-300 bg-red-50' : 'border-gray-200'
											]"
										/>
										<span v-if="!row.reference_no && row.amount > 0" class="absolute -top-1 -right-1 w-2 h-2 bg-red-500 rounded-full"></span>
									</div>
									<button
										@click="removeFinanceLenderRow(index)"
										class="p-2 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded transition-all flex-shrink-0"
										:title="__('Remove')"
									>
										<svg class="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
											<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
										</svg>
									</button>
								</div>
							</div>

							<!-- Desktop Layout (single row) -->
							<div class="hidden sm:flex items-center gap-2">
								<!-- Mode Selector -->
								<select
									v-model="row.mode"
									@change="handleModeChange(index)"
									class="w-24 flex-shrink-0 px-2 py-1.5 text-xs border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white"
								>
									<option value="Customer">{{ __('Customer') }}</option>
									<option value="Account">{{ __('Account') }}</option>
								</select>

								<!-- Finance Lender Selector -->
								<div class="relative flex-1 min-w-0">
									<input
										v-model="row.finance_lender_search"
										type="text"
										:placeholder="row.mode === 'Account' ? __('Search account...') : row.mode === 'Customer' ? __('Search customer...') : __('Select mode')"
										:disabled="!row.mode"
										class="w-full px-2 py-1.5 text-xs border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white disabled:bg-gray-100 disabled:cursor-not-allowed"
										@focus="showLenderDropdown(index)"
										@input="onLenderInput(index)"
											@blur="resolveTypedLender(index)"
										@keydown="handleLenderKeydown(index, $event)"
									/>
									<!-- Selected Lender Display Chip -->
									<div v-if="row.finance_lender && !row.showDropdown" class="absolute inset-0 flex items-center">
										<div class="flex items-center gap-1 mx-1 px-2 py-0.5 bg-purple-100 text-purple-700 rounded text-xs flex-1 min-w-0">
											<span class="truncate">{{ row.finance_lender }}</span>
											<button
												@click.stop="clearFinanceLender(index)"
												class="flex-shrink-0 text-purple-500 hover:text-purple-700"
											>
												<svg class="w-3 h-3" fill="currentColor" viewBox="0 0 20 20">
													<path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd"/>
												</svg>
											</button>
										</div>
									</div>
									<!-- Dropdown Results -->
									<div
										v-if="row.showDropdown && row.lenderOptions.length > 0"
										:data-lender-dropdown="index"
										class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl max-h-40 overflow-y-auto"
									>
										<div
											v-for="(option, optIndex) in row.lenderOptions"
											:key="option.name"
											data-lender-item
											@click="selectFinanceLender(index, option)"
											:class="['px-3 py-2 cursor-pointer border-b border-gray-100 last:border-b-0 transition-colors', optIndex === row.highlightedIndex ? 'bg-purple-100' : 'hover:bg-purple-50']"
										>
											<div class="font-medium text-xs text-gray-900">{{ option.name }}</div>
											<div v-if="option.label" class="text-[10px] text-gray-500">{{ option.label }}</div>
										</div>
									</div>
									<!-- No Results -->
									<div
										v-if="row.showDropdown && row.lenderOptions.length === 0 && row.finance_lender_search"
										class="absolute left-0 right-0 top-full mt-1 z-[9999] bg-white border border-gray-200 rounded-lg shadow-xl p-2"
									>
										<div class="text-xs text-gray-500 text-center">{{ __('No results') }}</div>
									</div>
								</div>

								<!-- Amount Input -->
								<div class="relative w-28 flex-shrink-0">
									<span class="absolute left-2 top-1/2 -translate-y-1/2 text-gray-400 text-xs">{{ currencySymbol }}</span>
									<input
										v-model.number="row.amount"
										type="number"
										step="0.01"
										min="0"
										placeholder="0.00"
										class="w-full ps-6 pe-2 py-1.5 text-xs font-semibold border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white text-end"
										@input="recalculateFinanceLenderTotals"
									/>
								</div>

								<!-- Reference No Input (Required) -->
								<div class="relative w-24 flex-shrink-0">
									<input
										v-model="row.reference_no"
										type="text"
										:placeholder="__('Ref No. *')"
										required
										:class="[
											'w-full px-2 py-1.5 text-xs border rounded focus:outline-none focus:ring-1 focus:ring-purple-500 focus:border-transparent bg-white',
											!row.reference_no && row.amount > 0 ? 'border-red-300 bg-red-50' : 'border-gray-200'
										]"
									/>
									<span v-if="!row.reference_no && row.amount > 0" class="absolute -top-1 -right-1 w-2 h-2 bg-red-500 rounded-full"></span>
								</div>

								<!-- Delete Button -->
								<button
									@click="removeFinanceLenderRow(index)"
									class="p-1 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded transition-all flex-shrink-0"
									:title="__('Remove')"
								>
									<svg class="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
										<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
									</svg>
								</button>
							</div>
							<p v-if="isLenderMissing(row)" class="mt-1 text-[11px] font-medium text-red-600">
								{{ __('Select a payment head from the list. This amount will not be saved until one is selected.') }}
							</p>
						</div>

						<!-- Empty State -->
						<div v-if="financeLenderPayments.length === 0" class="text-center py-6 bg-gray-50 border border-dashed border-gray-200 rounded-lg">
							<p class="text-xs text-gray-500">{{ __('Click "Add Entry" to add a finance lender payment') }}</p>
						</div>

						<!-- Total Summary -->
						<div v-if="financeLenderPayments.length > 0" class="bg-purple-50 border border-purple-200 rounded-lg p-3 mt-2">
							<div class="flex items-center justify-between">
								<span class="text-sm font-semibold text-gray-700">{{ __('Total Finance Lender Payments') }}</span>
								<span class="text-lg font-bold text-purple-600">{{ formatCurrency(financeLenderTotal) }}</span>
							</div>
						</div>
					</div>
				</div>

				<!-- Sales Persons Selection (Moved below Finance Lender Payments) -->
				<div v-if="settingsStore.enableSalesPersons" class="bg-gradient-to-r from-purple-50 to-indigo-50 border border-purple-200 rounded-lg p-3">
					<div class="flex items-center justify-between mb-2">
						<div class="flex items-center gap-2">
							<div class="w-6 h-6 rounded-full bg-purple-200 flex items-center justify-center">
								<svg class="w-4 h-4 text-purple-700" fill="none" stroke="currentColor" viewBox="0 0 24 24">
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/>
								</svg>
							</div>
							<span class="text-xs font-bold text-purple-900">
								{{ settingsStore.isMultipleSalesPersons
									? __('Sales Persons')
									: __('Sales Person')
								}}
								<span class="text-red-500 ms-0.5">*</span>
							</span>
							<span v-if="selectedSalesPersons.length === 0" class="text-xs font-medium text-red-600 bg-red-50 px-2 py-0.5 rounded border border-red-200">{{ __('Required') }}</span>
							<span v-if="selectedSalesPersons.length > 0" class="text-xs font-bold text-purple-600 bg-purple-100 px-2 py-0.5 rounded">
								{{ settingsStore.isSingleSalesPerson
									? __('1 selected')
									: __('{0} selected', [selectedSalesPersons.length]) }}
							</span>
						</div>
						<button
							v-if="selectedSalesPersons.length > 0"
							@click="clearSalesPersons"
							class="text-xs text-purple-700 hover:text-purple-900 font-semibold px-2 py-1 bg-purple-100 hover:bg-purple-200 rounded transition-colors"
						>
							{{ settingsStore.isSingleSalesPerson ? __('Clear') : __('Clear All') }}
						</button>
					</div>

					<!-- Search Input -->
					<div class="relative mb-2">
						<input
							v-model="salesPersonSearch"
							type="text"
							:placeholder="__('Search sales person...')"
							class="w-full px-3 py-2 ps-9 pe-8 text-xs border border-purple-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-500 focus:border-transparent bg-white"
							@focus="showSalesPersonDropdown = true"
							@blur="hideSalesPersonDropdown"
						/>
						<svg class="w-4 h-4 text-gray-400 absolute start-3 top-1/2 -translate-y-1/2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/>
						</svg>
						<button
							@click="refreshSalesPersons"
							:disabled="loadingSalesPersons"
							class="absolute end-2 top-1/2 -translate-y-1/2 text-purple-500 hover:text-purple-700 disabled:opacity-40 transition-colors"
							:title="__('Refresh')"
						>
							<svg :class="['w-4 h-4', loadingSalesPersons ? 'animate-spin' : '']" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/>
							</svg>
						</button>
					</div>

					<!-- Selected Sales Persons (Chips) -->
					<div v-if="selectedSalesPersons.length > 0" class="mb-2 flex flex-col gap-1.5">
						<div class="text-[10px] font-semibold text-purple-700 uppercase tracking-wide mb-1">{{ __('Selected:') }}</div>
						<div
							v-for="person in selectedSalesPersons"
							:key="person.sales_person"
							class="flex items-center justify-between p-2 bg-purple-100 border border-purple-300 rounded-lg"
						>
							<div class="flex items-center gap-2 flex-1">
								<button
									@click="removeSalesPerson(person.sales_person)"
									class="text-purple-600 hover:text-purple-800 hover:bg-purple-200 rounded p-0.5 transition-colors"
								>
									<svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 20 20">
										<path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd"/>
									</svg>
								</button>
								<span class="text-xs font-medium text-gray-900 flex-1">
									{{ person.sales_person_name || person.sales_person }}
								</span>
							</div>
							<!-- Only show allocation input for Multiple mode -->
							<div v-if="settingsStore.isMultipleSalesPersons" class="flex items-center gap-1">
								<input
									type="number"
									:value="person.allocated_percentage"
									@input="updateSalesPersonAllocation(person.sales_person, $event.target.value)"
									placeholder="%"
									min="0"
									max="100"
									step="1"
									class="w-14 px-1.5 py-1 text-xs font-semibold text-end border border-purple-300 rounded focus:outline-none focus:ring-1 focus:ring-purple-500 bg-white"
								/>
								<span class="text-xs text-gray-600 font-medium">%</span>
							</div>
							<!-- Show 100% badge for Single mode -->
							<div v-else class="text-xs font-semibold text-purple-700 bg-purple-200 px-2 py-1 rounded">
								100%
							</div>
						</div>

						<!-- Total Allocation Warning (only for Multiple mode) -->
						<div v-if="settingsStore.isMultipleSalesPersons && totalAllocation !== 100" class="flex items-center gap-2 p-2 bg-yellow-50 border border-yellow-300 rounded mt-2">
							<svg class="w-4 h-4 text-yellow-600 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20">
								<path fill-rule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clip-rule="evenodd"/>
							</svg>
							<span class="text-xs font-medium text-yellow-800">
								{{ __('Total: {0}% (should be 100%)', [totalAllocation]) }}
							</span>
						</div>
					</div>

					<!-- Available Sales Persons Dropdown -->
					<div v-if="showSalesPersonDropdown && filteredSalesPersons.length > 0" class="max-h-48 overflow-y-auto border border-purple-200 rounded-lg bg-white">
						<div
							v-for="person in filteredSalesPersons"
							:key="person.name"
							@mousedown="addSalesPerson(person)"
							class="flex items-center justify-between p-2 hover:bg-purple-50 cursor-pointer border-b border-purple-100 last:border-b-0 transition-colors"
						>
							<div class="flex items-center gap-2">
								<svg class="w-4 h-4 text-purple-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/>
								</svg>
								<div>
									<div class="text-xs font-medium text-gray-900">
										{{ person.sales_person_name || person.name }}
									</div>
									<div v-if="person.commission_rate" class="text-[10px] text-gray-500">
										{{ __('Commission: {0}%', [person.commission_rate]) }}
									</div>
								</div>
							</div>
						</div>
					</div>

					<!-- Empty State -->
					<div v-else-if="!showSalesPersonDropdown && selectedSalesPersons.length === 0 && !loadingSalesPersons" class="text-center py-3">
						<svg class="w-8 h-8 text-gray-300 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/>
						</svg>
						<div class="text-xs text-gray-500">{{ __('Click to add sales persons') }}</div>
					</div>

					<!-- Loading State -->
					<div v-if="loadingSalesPersons" class="text-center py-3">
						<div class="text-xs text-gray-500">{{ __('Loading sales persons...') }}</div>
					</div>

					<!-- No Results -->
					<div v-if="showSalesPersonDropdown && salesPersonSearch && filteredSalesPersons.length === 0 && !loadingSalesPersons" class="text-center py-3">
						<div class="text-xs text-gray-500">{{ __('No sales persons found') }}</div>
					</div>
				</div>

				<!-- Narration Section -->
				<div class="bg-gradient-to-r from-gray-50 to-slate-50 border border-gray-200 rounded-lg p-3">
					<div class="flex items-center gap-2 mb-2">
						<div class="w-6 h-6 rounded-full bg-gray-200 flex items-center justify-center">
							<svg class="w-4 h-4 text-gray-700" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"/>
							</svg>
						</div>
						<label class="text-xs font-bold text-gray-900">{{ __('Narration') }}</label>
					</div>
					<textarea
						v-model="narration"
						:placeholder="__('Enter narration/remarks for this invoice...')"
						rows="3"
						class="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-gray-500 focus:border-transparent bg-white resize-none"
					></textarea>
					<p class="mt-1 text-xs text-gray-500">{{ __('This will be saved as remarks on the invoice') }}</p>
				</div>
			</div>
		</template>

		<template #actions>
			<!-- Mobile Layout: Stacked buttons -->
			<div class="flex flex-col w-full gap-2 sm:hidden">
				<!-- Complete/Partial Payment Button -->
				<button
					@click="completePayment"
					:disabled="!canComplete || isSubmitting"
					:class="[
						'w-full inline-flex items-center justify-center gap-2 transition-colors focus:outline-none',
						'h-12 text-base font-semibold px-4 rounded-lg touch-manipulation',
						(!canComplete || isSubmitting)
							? 'bg-blue-300 text-white cursor-not-allowed'
							: 'bg-blue-600 text-white hover:bg-blue-700 active:bg-blue-800 focus-visible:ring-2 focus-visible:ring-blue-400'
					]"
				>
					<svg class="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
						<path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/>
					</svg>
					<span>{{ paymentButtonText }}</span>
				</button>

				<!-- Pay on Account Button (if credit sales enabled) -->
				<button
					v-if="allowCreditSale"
					@click="addCreditAccountPayment"
					:disabled="paymentEntries.length > 0"
					:class="[
						'w-full inline-flex items-center justify-center gap-2 transition-colors focus:outline-none',
						'h-12 text-base font-semibold px-4 rounded-lg touch-manipulation',
						paymentEntries.length > 0
							? 'bg-orange-300 text-white cursor-not-allowed'
							: 'bg-orange-500 text-white hover:bg-orange-600 active:bg-orange-700 focus-visible:ring-2 focus-visible:ring-orange-400'
					]"
				>
					<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
					</svg>
					<span>{{ __('Pay on Account') }}</span>
				</button>

				<!-- Apply Credit Button (if available) - full width on mobile -->
				<button
					v-if="allowCreditSale && totalAvailableCredit > 0 && remainingAmount > 0"
					@click="applyCustomerCredit"
					class="w-full inline-flex items-center justify-center gap-2 h-11 px-4 text-sm font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 active:bg-emerald-200 rounded-lg transition-colors touch-manipulation"
				>
					<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/>
					</svg>
					<span>{{ __('Apply Credit') }}</span>
				</button>

				<!-- Secondary row: Clear and Cancel - equal width side by side -->
				<div class="flex items-center gap-2 mt-1">
					<button
						@click="clearAll"
						:disabled="paymentEntries.length === 0"
						:class="[
							'flex-1 inline-flex items-center justify-center gap-1.5 h-11 px-3 text-sm font-medium rounded-lg transition-colors touch-manipulation',
							paymentEntries.length === 0
								? 'text-gray-400 bg-gray-50 cursor-not-allowed'
								: 'text-red-600 bg-red-50 hover:bg-red-100 active:bg-red-200'
						]"
					>
						<svg class="w-4 h-4 rtl:scale-x-[-1]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/>
						</svg>
						<span>{{ __('Clear') }}</span>
					</button>

					<button
						@click="show = false"
						class="flex-1 inline-flex items-center justify-center gap-1.5 h-11 px-3 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 active:bg-gray-300 rounded-lg transition-colors touch-manipulation"
					>
						<span>{{ __('Cancel') }}</span>
					</button>
				</div>
			</div>

			<!-- Desktop Layout: Single row with proper alignment -->
			<div class="hidden sm:flex items-center justify-between w-full gap-3">
				<!-- Start: Secondary actions -->
				<div class="flex items-center gap-2">
					<!-- Clear Button -->
					<button
						v-if="paymentEntries.length > 0"
						@click="clearAll"
						class="inline-flex items-center justify-center gap-1.5 h-9 px-3 text-sm font-medium text-red-600 bg-red-50 hover:bg-red-100 active:bg-red-200 rounded-lg transition-colors"
					>
						<svg class="w-4 h-4 rtl:scale-x-[-1]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/>
						</svg>
						<span>{{ __('Clear All') }}</span>
					</button>

					<!-- Apply Credit Button (if available) -->
					<button
						v-if="allowCreditSale && totalAvailableCredit > 0 && remainingAmount > 0"
						@click="applyCustomerCredit"
						class="inline-flex items-center justify-center gap-1.5 h-9 px-3 text-sm font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 active:bg-emerald-200 rounded-lg transition-colors"
					>
						<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/>
						</svg>
						<span>{{ __('Apply Credit') }}</span>
					</button>
				</div>

				<!-- End: Primary actions -->
				<div class="flex items-center gap-2">
					<!-- Cancel Button -->
					<button
						@click="show = false"
						class="inline-flex items-center justify-center h-9 px-4 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 active:bg-gray-300 rounded-lg transition-colors"
					>
						{{ __('Cancel') }}
					</button>

					<!-- Pay on Account Button (if credit sales enabled) -->
					<button
						v-if="allowCreditSale"
						@click="addCreditAccountPayment"
						:disabled="paymentEntries.length > 0"
						:class="[
							'inline-flex items-center justify-center gap-2 transition-colors focus:outline-none',
							'h-9 text-sm font-semibold px-4 rounded-lg',
							paymentEntries.length > 0
								? 'bg-orange-300 text-white cursor-not-allowed'
								: 'bg-orange-500 text-white hover:bg-orange-600 active:bg-orange-700 focus-visible:ring-2 focus-visible:ring-orange-400'
						]"
					>
						<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
						</svg>
						<span>{{ __('Pay on Account') }}</span>
					</button>

					<!-- Complete/Partial Payment Button -->
					<button
						@click="completePayment"
						:disabled="!canComplete || isSubmitting"
						:class="[
							'inline-flex items-center justify-center gap-2 transition-colors focus:outline-none',
							'h-9 text-sm font-semibold px-5 rounded-lg',
							(!canComplete || isSubmitting)
								? 'bg-blue-300 text-white cursor-not-allowed'
								: 'bg-blue-600 text-white hover:bg-blue-700 active:bg-blue-800 focus-visible:ring-2 focus-visible:ring-blue-400'
						]"
					>
						<svg class="w-4 h-4" fill="currentColor" viewBox="0 0 20 20">
							<path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/>
						</svg>
						<span>{{ paymentButtonText }}</span>
					</button>
				</div>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { usePOSSettingsStore } from "@/stores/posSettings"
import { usePOSCartStore } from "@/stores/posCart"
import { formatCurrency as formatCurrencyUtil, getCurrencySymbol } from "@/utils/currency"
import { getPaymentIcon } from "@/utils/payment"
import { offlineWorker } from "@/utils/offline/workerClient"
import { Dialog, createResource } from "frappe-ui"
import { computed, nextTick, ref, watch } from "vue"
import { useToast } from "@/composables/useToast"

const settingsStore = usePOSSettingsStore()
const cartStore = usePOSCartStore()
const { showWarning } = useToast()

const props = defineProps({
	modelValue: Boolean,
	grandTotal: {
		type: Number,
		default: 0,
	},
	subtotal: {
		type: Number,
		default: 0,
	},
	posProfile: String,
	currency: {
		type: String,
		default: "USD",
	},
	isOffline: {
		type: Boolean,
		default: false,
	},
	allowPartialPayment: {
		type: Boolean,
		default: false,
	},
	allowCreditSale: {
		type: Boolean,
		default: false,
	},
	customer: {
		type: [String, Object],
		default: null,
	},
	isCreditCustomer: {
		type: Boolean,
		default: false,
	},
	company: {
		type: String,
		default: "",
	},
	additionalDiscount: {
		type: Number,
		default: 0,
	},
	discountLedger: {
		type: Array,
		default: () => [],
	},
})

const emit = defineEmits(["update:modelValue", "payment-completed", "update-additional-discount"])

const show = computed({
	get: () => props.modelValue,
	set: (val) => emit("update:modelValue", val),
})

const paymentMethods = ref([])
const loadingPaymentMethods = ref(false)
const lastSelectedMethod = ref(null)
const customAmount = ref("")
const paymentEntries = ref([])
const customerCredit = ref([])
const customerBalance = ref({ total_outstanding: 0, total_credit: 0, net_balance: 0 })
const loadingCredit = ref(false)

// Finance Lender Payments state
const financeLenderPayments = ref([])
const loadingFinanceLenders = ref(false)

// Advances state
const advances = ref([])
const loadingAdvances = ref(false)

// Submission lock — prevents double-click / double-emit before dialog closes
const isSubmitting = ref(false)
// Per-open UUID sent to backend for idempotent deduplication on network retry
const idempotencyKey = ref('')

// Discount Ledger state
const discountLedgerRows = ref([])

const discountLedgerTotal = computed(() =>
	discountLedgerRows.value.reduce((sum, row) => sum + (row.actual_discount || 0), 0)
)

const paymentMethodsResource = createResource({
	url: "pos_next.api.pos_profile.get_payment_methods",
	makeParams() {
		return {
			pos_profile: props.posProfile,
		}
	},
	auto: false,
	onSuccess(data) {
		paymentMethods.value = data?.message || data || []
		// Set first method as last selected for quick amounts
		if (paymentMethods.value.length > 0) {
			const defaultMethod = paymentMethods.value.find((m) => m.default)
			lastSelectedMethod.value = defaultMethod || paymentMethods.value[0]
		}
	},
})
const searchDiscountAccountResource = createResource({
	url: 'frappe.client.get_list',
	auto: false,
})

const customerCreditResource = createResource({
	url: "pos_next.api.credit_sales.get_available_credit",
	makeParams() {
		const customerName = props.customer?.name || props.customer
		console.log('[PaymentDialog] Fetching credit for customer:', customerName)
		return {
			customer: customerName,
			company: props.company,
			pos_profile: props.posProfile,
		}
	},
	auto: false,
	onSuccess(data) {
		console.log('[PaymentDialog] Customer credit loaded:', data)
		customerCredit.value = data || []
		loadingCredit.value = false
		console.log('[PaymentDialog] Total available credit:', totalAvailableCredit.value)
	},
	onError(error) {
		console.error("[PaymentDialog] Error loading customer credit:", error)
		customerCredit.value = []
		loadingCredit.value = false
	},
})

const customerBalanceResource = createResource({
	url: "pos_next.api.credit_sales.get_customer_balance",
	makeParams() {
		const customerName = props.customer?.name || props.customer
		console.log('[PaymentDialog] Fetching balance for customer:', customerName)
		return {
			customer: customerName,
			company: props.company,
		}
	},
	auto: false,
	onSuccess(data) {
		console.log('[PaymentDialog] Customer balance loaded:', data)
		customerBalance.value = data || { total_outstanding: 0, total_credit: 0, net_balance: 0 }
		console.log('[PaymentDialog] Net balance:', customerBalance.value.net_balance)
	},
	onError(error) {
		console.error("[PaymentDialog] Error loading customer balance:", error)
		customerBalance.value = { total_outstanding: 0, total_credit: 0, net_balance: 0 }
	},
})

// Sales Persons state
const salesPersons = ref([])
const selectedSalesPersons = ref([])
const salesPersonSearch = ref('')
const showSalesPersonDropdown = ref(false)
const loadingSalesPersons = ref(false)

// Narration state
const narration = ref('')

const salesPersonsResource = createResource({
	url: "pos_next.api.pos_profile.get_sales_persons",
	makeParams() {
		return {
			pos_profile: props.posProfile,
		}
	},
	auto: false,
	onSuccess(data) {
		console.log('[PaymentDialog] Sales persons loaded:', data)
		salesPersons.value = data?.message || data || []
		loadingSalesPersons.value = false
	},
	onError(error) {
		console.error("[PaymentDialog] Error loading sales persons:", error)
		salesPersons.value = []
		loadingSalesPersons.value = false
	},
})

// Resource for searching Bank/Cash accounts
const searchAccountsResource = createResource({
	url: "pos_next.api.finance_lender.search_accounts",
	makeParams({ search_term }) {
		return {
			search_term: search_term || '',
			company: props.company,
		}
	},
	auto: false,
})

// Resource for searching Finance Lender customers
const searchFinanceLendersResource = createResource({
	url: "pos_next.api.finance_lender.search_finance_lenders",
	makeParams({ search_term, pos_profile }) {
		return {
			search_term: search_term || '',
			pos_profile: pos_profile || '',
		}
	},
	auto: false,
})

// Resource for fetching advances
const advancesResource = createResource({
	url: "pos_next.api.credit_sales.get_advances",
	makeParams() {
		const customerName = props.customer?.name || props.customer
		return {
			customer: customerName,
			company: props.company,
		}
	},
	auto: false,
	onSuccess(data) {
		console.log('[PaymentDialog] Advances loaded:', data)
		advances.value = data || []
		loadingAdvances.value = false
	},
	onError(error) {
		console.error("[PaymentDialog] Error loading advances:", error)
		advances.value = []
		loadingAdvances.value = false
	},
})

// Computed: Total allocated advances
const advancesTotal = computed(() => {
	return round2(advances.value.reduce((sum, adv) => sum + (adv.allocated_amount || 0), 0))
})

// Computed: Filter sales persons based on search and exclude already selected
const filteredSalesPersons = computed(() => {
	const selectedIds = selectedSalesPersons.value.map(p => p.sales_person)
	const searchLower = (salesPersonSearch.value || '').toLowerCase()

	return salesPersons.value
		.filter(person => {
			// Exclude already selected
			if (selectedIds.includes(person.name)) {
				return false
			}
			// If there's a search term, filter by it; otherwise show all
			if (searchLower) {
				const name = (person.sales_person_name || person.name || '').toLowerCase()
				return name.includes(searchLower)
			}
			return true // Show all when no search term
		})
		.slice(0, 20) // Limit to 20 results for performance
})

// Computed for total allocation percentage
const totalAllocation = computed(() => {
	return selectedSalesPersons.value.reduce((sum, person) => {
		return sum + (person.allocated_percentage || 0)
	}, 0)
})

// Helper functions for sales persons
function addSalesPerson(person) {
	// For Single mode, replace the existing selection
	if (settingsStore.isSingleSalesPerson) {
		selectedSalesPersons.value = [{
			sales_person: person.name,
			sales_person_name: person.sales_person_name || person.name,
			allocated_percentage: 100, // Always 100% for single mode
			commission_rate: person.commission_rate,
		}]
	} else {
		// For Multiple mode, add to the list
		// Calculate default allocation
		const defaultAllocation = selectedSalesPersons.value.length === 0 ? 100 : 0

		selectedSalesPersons.value.push({
			sales_person: person.name,
			sales_person_name: person.sales_person_name || person.name,
			allocated_percentage: defaultAllocation,
			commission_rate: person.commission_rate,
		})
	}

	// Clear search and hide dropdown after adding
	salesPersonSearch.value = ''
	showSalesPersonDropdown.value = false
}

function removeSalesPerson(personName) {
	const index = selectedSalesPersons.value.findIndex(p => p.sales_person === personName)
	if (index > -1) {
		selectedSalesPersons.value.splice(index, 1)
	}
}

function updateSalesPersonAllocation(personName, value) {
	const person = selectedSalesPersons.value.find(p => p.sales_person === personName)
	if (person) {
		person.allocated_percentage = Number.parseFloat(value) || 0
	}
}

function clearSalesPersons() {
	selectedSalesPersons.value = []
	salesPersonSearch.value = ''
	showSalesPersonDropdown.value = false
}

function hideSalesPersonDropdown() {
	// Delay hiding to allow click event on dropdown items to fire
	setTimeout(() => {
		showSalesPersonDropdown.value = false
	}, 200)
}

function refreshSalesPersons() {
	loadingSalesPersons.value = true
	salesPersonsResource.fetch()
}

// Load payment methods - from cache if offline, from server if online
async function loadPaymentMethods() {
	// Guard: Don't load if posProfile is not set or already loading
	if (!props.posProfile) {
		console.warn(
			"PaymentDialog: Cannot load payment methods - posProfile is not set",
		)
		return
	}

	// Skip if already loading or already loaded for this profile
	if (loadingPaymentMethods.value) {
		return
	}

	loadingPaymentMethods.value = true

	try {
		if (props.isOffline) {
			// Load from cache when offline using worker
			const cached = await offlineWorker.getCachedPaymentMethods(props.posProfile)
			if (cached && cached.length > 0) {
				paymentMethods.value = cached
				if (paymentMethods.value.length > 0) {
					const defaultMethod = paymentMethods.value.find((m) => m.default)
					lastSelectedMethod.value = defaultMethod || paymentMethods.value[0]
				}
			}
		} else {
			// Load from server when online
			await paymentMethodsResource.fetch()
		}
	} catch (error) {
		console.error("Error loading payment methods:", error)
	} finally {
		loadingPaymentMethods.value = false
	}
}

// Currency symbol for display
const currencySymbol = computed(() => getCurrencySymbol(props.currency))

// Helper to round to 2 decimal places (handles floating-point precision)
const round2 = (val) => Number(Number(val).toFixed(2))

const totalPaid = computed(() => {
	// Include both advances and finance lender payments
	return round2(advancesTotal.value + financeLenderTotal.value)
})

// A row is submitted only when it has an amount, a mode and a lender picked
// from the list. Rows with an amount but no picked lender used to be counted
// in the total yet dropped on submit, leaving the invoice partly paid.
function isLenderRowValid(row) {
	return (row.amount || 0) > 0 && !!row.mode && !!row.finance_lender
}

function isLenderMissing(row) {
	return (row.amount || 0) > 0 && !row.finance_lender
}

const hasRowsMissingLender = computed(() =>
	financeLenderPayments.value.some(isLenderMissing)
)

// Finance Lender Total
const financeLenderTotal = computed(() => {
	// Only rows with a selected lender are submitted, so only they count as paid
	const sum = financeLenderPayments.value.reduce(
		(sum, row) => sum + (isLenderRowValid(row) ? (row.amount || 0) : 0),
		0,
	)
	return round2(sum)
})

const totalAvailableCredit = computed(() => {
	// Use net_balance: negative means customer has credit, positive means they owe
	// Return negative of net_balance so positive = credit available, negative = outstanding
	return round2(-customerBalance.value.net_balance)
})

const remainingAmount = computed(() => {
	const remaining = round2(props.grandTotal) - totalPaid.value
	return remaining > 0 ? round2(remaining) : 0
})

const changeAmount = computed(() => {
	const change = totalPaid.value - round2(props.grandTotal)
	return change > 0 ? round2(change) : 0
})

// Check if customer is a Credit Customer (can complete without payments)
// Determined by custom_stop_auto_creation flag on the customer's Customer Group
const isCreditCustomer = computed(() => props.isCreditCustomer)

const canComplete = computed(() => {
	// Credit Customers can complete payment without any payments filled in
	// This creates a credit sale (Pay on Account)
	if (isCreditCustomer.value) {
		return true
	}

	// Disallow completing payment when entered amount exceeds the bill total
	if (changeAmount.value > 0) {
		return false
	}

	// Sales person is mandatory when the feature is enabled
	if (settingsStore.enableSalesPersons && selectedSalesPersons.value.length === 0) {
		return false
	}

	// Never complete while a payment row's lender is not picked: it would be dropped
	if (hasRowsMissingLender.value) {
		return false
	}

	// Check if we have valid finance lender payments
	const hasValidFinanceLenderPayments = financeLenderPayments.value.length > 0 &&
		financeLenderPayments.value.some(row => row.amount > 0 && row.mode && row.finance_lender)

	// Check if we have valid advances
	const hasValidAdvances = advancesTotal.value > 0

	// Check if all finance lender rows with amounts have reference numbers (required)
	const allRowsHaveRefNo = financeLenderPayments.value
		.filter(row => row.amount > 0)
		.every(row => row.reference_no && row.reference_no.trim() !== '')

	// Has valid payment means either advances or finance lender payments (or both)
	const hasValidPayments = hasValidAdvances || hasValidFinanceLenderPayments

	// If partial payment is allowed, can complete with any amount > 0
	if (props.allowPartialPayment) {
		return totalPaid.value > 0 && hasValidPayments && allRowsHaveRefNo
	}
	// Otherwise require full payment (remaining amount should be 0)
	return remainingAmount.value === 0 && hasValidPayments && allRowsHaveRefNo
})

const paymentButtonText = computed(() => {
	if (remainingAmount.value === 0) {
		return __("Complete Payment")
	}
	if (props.allowPartialPayment && totalPaid.value > 0) {
		return __("Partial Payment")
	}
	return __("Complete Payment")
})

const quickAmounts = computed(() => {
	const remaining = remainingAmount.value
	if (remaining <= 0) {
		return [10, 20, 50, 100]
	}

	const amounts = new Set()
	const exactAmount = Math.ceil(remaining)

	// Always include exact amount first
	amounts.add(exactAmount)

	// Determine appropriate denominations based on amount size
	// For amounts < 50, use smaller denominations
	// For amounts >= 50, skip to larger denominations for meaningful differences
	let denominations
	if (remaining < 20) {
		denominations = [5, 10, 20, 50]
	} else if (remaining < 100) {
		denominations = [10, 20, 50, 100]
	} else if (remaining < 500) {
		denominations = [50, 100, 200, 500]
	} else if (remaining < 2000) {
		denominations = [100, 200, 500, 1000]
	} else {
		denominations = [500, 1000, 2000, 5000]
	}

	// Minimum gap between suggestions (at least 5% or 5, whichever is larger)
	const minGap = Math.max(5, exactAmount * 0.05)

	// Helper to check if amount is far enough from existing amounts
	const isFarEnough = (newAmt) => {
		for (const existing of amounts) {
			if (Math.abs(newAmt - existing) < minGap) return false
		}
		return true
	}

	// Add round-up amounts for each denomination
	for (const denom of denominations) {
		if (amounts.size >= 4) break

		// Round up to next multiple of this denomination
		const roundedUp = Math.ceil(remaining / denom) * denom

		// Add if it's meaningfully different from exact amount
		if (roundedUp > exactAmount && isFarEnough(roundedUp)) {
			amounts.add(roundedUp)
		}

		// Also add one step higher for convenience (e.g., 350 when remaining is 299)
		if (amounts.size < 4) {
			const oneStepUp = roundedUp + denom
			if (oneStepUp > exactAmount && isFarEnough(oneStepUp)) {
				amounts.add(oneStepUp)
			}
		}
	}

	// Convert to array, sort, and limit to 4
	return Array.from(amounts)
		.filter((amt) => amt > 0)
		.sort((a, b) => a - b)
		.slice(0, 4)
})

// Preload payment methods when posProfile is set (before dialog opens)
watch(
	() => props.posProfile,
	(newProfile) => {
		if (newProfile) {
			console.log('[PaymentDialog] Preloading payment methods for profile:', newProfile)
			loadPaymentMethods()
			// Also preload sales persons if enabled
			if (settingsStore.enableSalesPersons && salesPersons.value.length === 0) {
				loadingSalesPersons.value = true
				salesPersonsResource.fetch()
			}
		}
	},
	{ immediate: true } // Load immediately if posProfile is already set
)

watch(show, (newVal) => {
	if (newVal) {
		// Reset state when dialog opens
		paymentEntries.value = []
		customAmount.value = ""
		lastSelectedMethod.value = null
		customerCredit.value = []
		customerBalance.value = { total_outstanding: 0, total_credit: 0, net_balance: 0 }
		selectedSalesPersons.value = []
		salesPersonSearch.value = ''
		showSalesPersonDropdown.value = false

		// Reset finance lender payments and add default row
		financeLenderPayments.value = []

		// Reset advances
		advances.value = []

		// Reset narration
		narration.value = ''

		// Reset submission lock and generate a fresh idempotency key for this payment attempt
		isSubmitting.value = false
		idempotencyKey.value = crypto.randomUUID()

		// Add default Finance Lender row with Customer mode selected
		// Use nextTick to ensure the array is reactive before adding
		setTimeout(() => {
			addFinanceLenderRow()
		}, 100)

		// Debug logging
		console.log('[PaymentDialog] Dialog opened with props:', {
			allowCreditSale: props.allowCreditSale,
			customer: props.customer,
			company: props.company,
			posProfile: props.posProfile
		})

		// Set default payment method if already loaded
		if (paymentMethods.value.length > 0 && !lastSelectedMethod.value) {
			const defaultMethod = paymentMethods.value.find((m) => m.default)
			lastSelectedMethod.value = defaultMethod || paymentMethods.value[0]
		}

		// Load customer credit and balance if enabled and customer is selected
		if (props.allowCreditSale && props.customer && props.company) {
			console.log('[PaymentDialog] Loading customer credit and balance...')
			loadingCredit.value = true
			customerCreditResource.fetch()
			customerBalanceResource.fetch()
		} else {
			console.log('[PaymentDialog] Not loading credit because:', {
				allowCreditSale: props.allowCreditSale,
				hasCustomer: !!props.customer,
				hasCompany: !!props.company
			})
		}
	}
})

// One-click payment - adds remaining amount with selected method
function quickAddPayment(method) {
	console.log('[PaymentDialog] Quick add payment:', {
		method: method.mode_of_payment,
		remainingAmount: remainingAmount.value,
		currentEntries: paymentEntries.value.length
	})

	if (remainingAmount.value === 0) return

	lastSelectedMethod.value = method

	paymentEntries.value.push({
		mode_of_payment: method.mode_of_payment,
		amount: Number.parseFloat(remainingAmount.value.toFixed(2)),
		type: method.type || __('Cash'),
	})

	console.log('[PaymentDialog] Payment added, new entries:', paymentEntries.value)
	customAmount.value = ""
}

// Add custom amount for a method
function addCustomPayment(method, amount) {
	console.log('[PaymentDialog] Add custom payment:', {
		method: method.mode_of_payment,
		amount: amount,
		currentEntries: paymentEntries.value.length
	})

	const amt = Number.parseFloat(amount)
	if (!amt || amt <= 0) return

	paymentEntries.value.push({
		mode_of_payment: method.mode_of_payment,
		amount: amt,
		type: method.type || __('Cash'),
	})

	console.log('[PaymentDialog] Payment added, new entries:', paymentEntries.value)
	customAmount.value = ""
}

// Apply existing customer credit to payment
function applyCustomerCredit() {
	console.log('[PaymentDialog] Apply customer credit:', {
		totalCredit: totalAvailableCredit.value,
		remainingAmount: remainingAmount.value,
		currentEntries: paymentEntries.value.length
	})

	if (remainingAmount.value === 0 || totalAvailableCredit.value === 0) return

	// Calculate how much credit to apply (min of remaining amount and available credit)
	const creditToApply = Math.min(remainingAmount.value, totalAvailableCredit.value)

	// Add credit as a payment entry
	paymentEntries.value.push({
		mode_of_payment: "Customer Credit",
		amount: Number.parseFloat(creditToApply.toFixed(2)),
		type: "Credit",
		is_customer_credit: true,
		credit_details: customerCredit.value.map(credit => ({
			...credit,
			credit_to_redeem: 0  // Will be calculated on backend
		}))
	})

	console.log('[PaymentDialog] Existing credit applied, new entries:', paymentEntries.value)
}

// Add "Pay on Account" - Credit Sale (invoice with outstanding amount)
function addCreditAccountPayment() {
	console.log('[PaymentDialog] Add credit account payment (Pay Later):', {
		grandTotal: props.grandTotal,
		currentPaid: totalPaid.value,
		remainingAmount: remainingAmount.value
	})

	// Close dialog and complete as credit sale (0 payment)
	// The backend will create an invoice with outstanding amount
	const paymentData = {
		payments: [],  // No payments - full amount on credit
		change_amount: 0,
		is_partial_payment: false,
		is_credit_sale: true,  // Mark as credit sale
		paid_amount: 0,
		outstanding_amount: props.grandTotal,
	}

	console.log('[PaymentDialog] Emitting credit sale payment-completed:', paymentData)
	emit("payment-completed", paymentData)
	show.value = false
}

function removePaymentEntry(index) {
	paymentEntries.value.splice(index, 1)
}

function updatePaymentEntry(index, value) {
	const amt = Number.parseFloat(value)
	if (amt && amt > 0) {
		paymentEntries.value[index].amount = amt
	}
}

function clearAll() {
	paymentEntries.value = []
	customAmount.value = ""
	financeLenderPayments.value = []
}

// ============================================
// Finance Lender Payment Methods
// ============================================

function addFinanceLenderRow() {
	const newIndex = financeLenderPayments.value.length
	financeLenderPayments.value.push({
		mode: 'Customer',  // Default to Customer mode
		finance_lender: '',
		finance_lender_search: '',
		amount: 0,
		reference_no: '',
		showDropdown: true,  // Show dropdown immediately
		lenderOptions: [],
		highlightedIndex: -1
	})
	// Auto-search to populate dropdown with Finance Lender customers
	searchFinanceLender(newIndex)
}

function removeFinanceLenderRow(index) {
	financeLenderPayments.value.splice(index, 1)
}

function handleModeChange(index) {
	const row = financeLenderPayments.value[index]
	// Clear the lender selection when mode changes
	row.finance_lender = ''
	row.finance_lender_search = ''
	row.lenderOptions = []
	row.showDropdown = false
	row.highlightedIndex = -1
}

function showLenderDropdown(index) {
	const row = financeLenderPayments.value[index]
	if (row.mode) {
		row.showDropdown = true
		// Trigger search with empty string to show initial options
		searchFinanceLender(index)
	}
}

async function searchFinanceLender(index) {
	const row = financeLenderPayments.value[index]
	if (!row.mode) return

	row.showDropdown = true
	const searchTerm = row.finance_lender_search || ''

	console.log('[PaymentDialog] searchFinanceLender:', {
		index,
		mode: row.mode,
		searchTerm,
		company: props.company
	})

	try {
		if (row.mode === 'Account') {
			// Search for Bank/Cash accounts
			console.log('[PaymentDialog] Searching accounts with company:', props.company)
			const result = await searchAccountsResource.submit({
				search_term: searchTerm
			})
			console.log('[PaymentDialog] Account search result:', result)
			row.lenderOptions = (result || []).map(acc => ({
				name: acc.name,
				label: acc.account_type || ''
			}))
			row.highlightedIndex = -1
		} else if (row.mode === 'Customer') {
			// Check if we have cached finance lender options from cartStore
			const cachedOptions = cartStore.financeLenderOptions
			if (cachedOptions && cachedOptions.length > 0 && !searchTerm) {
				// Use cached options when no search term
				row.lenderOptions = cachedOptions.map(cust => ({
					name: cust.name,
					label: cust.customer_name || ''
				}))
			} else if (cachedOptions && cachedOptions.length > 0 && searchTerm) {
				// Filter from cache when there's a search term
				const searchLower = searchTerm.toLowerCase()
				row.lenderOptions = cachedOptions
					.filter(cust => 
						(cust.name && cust.name.toLowerCase().includes(searchLower)) ||
						(cust.customer_name && cust.customer_name.toLowerCase().includes(searchLower))
					)
					.map(cust => ({
						name: cust.name,
						label: cust.customer_name || ''
					}))
			} else {
				// Fallback to API if no cache available
				const result = await searchFinanceLendersResource.submit({
					search_term: searchTerm,
					pos_profile: props.posProfile,
				})
				console.log('[PaymentDialog] Customer search result:', result)
				row.lenderOptions = (result || []).map(cust => ({
					name: cust.name,
					label: cust.customer_name || ''
				}))
			}
			row.highlightedIndex = -1
		}
	} catch (error) {
		console.error('Error searching finance lenders:', error)
		row.lenderOptions = []
		row.highlightedIndex = -1
	}
}

function selectFinanceLender(index, option) {
	const row = financeLenderPayments.value[index]
	row.finance_lender = option.name
	row.finance_lender_search = option.name
	row.showDropdown = false
	row.lenderOptions = []
}

function onLenderInput(index) {
	const row = financeLenderPayments.value[index]
	// Typed text no longer matches the picked lender: clear it so the row is
	// not shown as selected with a different name
	if (row.finance_lender && row.finance_lender_search !== row.finance_lender) {
		row.finance_lender = ''
	}
	searchFinanceLender(index)
}

function resolveTypedLender(index) {
	// Delay so a click on a dropdown option is handled first
	setTimeout(() => {
		const row = financeLenderPayments.value[index]
		if (!row || row.finance_lender) return
		const typed = (row.finance_lender_search || '').trim().toLowerCase()
		if (!typed) return
		const candidates = [
			...(row.lenderOptions || []),
			...(row.mode === 'Customer'
				? (cartStore.financeLenderOptions || []).map(c => ({ name: c.name, label: c.customer_name || '' }))
				: []),
		]
		const exact = candidates.filter(o =>
			(o.name || '').toLowerCase() === typed || (o.label || '').toLowerCase() === typed
		)
		const unique = [...new Set(exact.map(o => o.name))]
		if (unique.length === 1) {
			selectFinanceLender(index, { name: unique[0] })
		}
	}, 200)
}

function clearFinanceLender(index) {
	const row = financeLenderPayments.value[index]
	row.finance_lender = ''
	row.finance_lender_search = ''
	row.showDropdown = false
	row.highlightedIndex = -1
}

function handleLenderKeydown(index, event) {
	const row = financeLenderPayments.value[index]
	if (!row.showDropdown || row.lenderOptions.length === 0) return
	if (event.key === 'ArrowDown') {
		event.preventDefault()
		row.highlightedIndex = Math.min(row.highlightedIndex + 1, row.lenderOptions.length - 1)
		scrollLenderItemIntoView(index)
	} else if (event.key === 'ArrowUp') {
		event.preventDefault()
		row.highlightedIndex = Math.max(row.highlightedIndex - 1, 0)
		scrollLenderItemIntoView(index)
	} else if (event.key === 'Enter' && row.highlightedIndex >= 0) {
		event.preventDefault()
		selectFinanceLender(index, row.lenderOptions[row.highlightedIndex])
	} else if (event.key === 'Escape') {
		row.showDropdown = false
		row.highlightedIndex = -1
	}
}

function scrollLenderItemIntoView(index) {
	nextTick(() => {
		// Two dropdowns exist in DOM (mobile + desktop) — pick the visible one
		const allDropdowns = document.querySelectorAll(`[data-lender-dropdown="${index}"]`)
		const dropdown = Array.from(allDropdowns).find(el => el.offsetParent !== null)
		if (!dropdown) return
		const items = dropdown.querySelectorAll('[data-lender-item]')
		const row = financeLenderPayments.value[index]
		const item = items[row.highlightedIndex]
		if (!item) return
		const elHeight = item.offsetHeight
		const scrollTop = dropdown.scrollTop
		const viewport = scrollTop + dropdown.clientHeight
		const elOffset = elHeight * row.highlightedIndex
		if (elOffset < scrollTop || (elOffset + elHeight) > viewport) {
			dropdown.scrollTop = elOffset
		}
	})
}

function recalculateFinanceLenderTotals() {
	// Totals are computed automatically via the computed property
	// This function is a placeholder for any additional logic if needed
}

// Close dropdown when clicking outside
function handleClickOutside(event) {
	financeLenderPayments.value.forEach(row => {
		row.showDropdown = false
	})
}

// ============================================
// End Finance Lender Payment Methods
// ============================================

// ============================================
// Advances Methods
// ============================================

function fetchAdvances() {
	if (!props.customer || !props.company) {
		console.warn('[PaymentDialog] Cannot fetch advances - customer or company missing')
		return
	}

	loadingAdvances.value = true
	advancesResource.fetch()
}

function validateAdvanceAllocation(index) {
	const advance = advances.value[index]
	if (!advance) return

	// Ensure allocated amount doesn't exceed available amount
	if (advance.allocated_amount > advance.advance_amount) {
		advance.allocated_amount = advance.advance_amount
	}

	// Ensure non-negative
	if (advance.allocated_amount < 0) {
		advance.allocated_amount = 0
	}
}

function fillAdvanceAmount(index) {
	const advance = advances.value[index]
	if (!advance) return

	// Calculate remaining amount that can be filled
	const currentTotal = advancesTotal.value - (advance.allocated_amount || 0)
	const maxAllowable = Math.min(advance.advance_amount, remainingAmount.value + (advance.allocated_amount || 0))

	advance.allocated_amount = maxAllowable
}

function clearAdvances() {
	advances.value.forEach(adv => {
		adv.allocated_amount = 0
	})
}

// ============================================
// End Advances Methods
// ============================================

function completePayment() {
	console.log('[PaymentDialog] Complete payment called:', {
		canComplete: canComplete.value,
		totalPaid: totalPaid.value,
		grandTotal: props.grandTotal,
		allowPartialPayment: props.allowPartialPayment,
		financeLenderPayments: financeLenderPayments.value,
		salesPersons: selectedSalesPersons.value
	})

	if (!canComplete.value || isSubmitting.value) {
		console.warn('[PaymentDialog] Cannot complete - validation failed or already submitting')
		return
	}

	// Lock the button immediately to prevent double-click before dialog closes
	isSubmitting.value = true

	// Check if payment is partial based on remaining amount (not totalPaid vs grandTotal)
	// This correctly accounts for advances + finance lender payments
	const isPartial = remainingAmount.value > 0

	// Convert finance lender payments to the format expected by backend
	// These will be saved to custom_finance_lender_payments child table
	const financeLenderPaymentsData = financeLenderPayments.value
		.filter(row => row.amount > 0 && row.mode && row.finance_lender)
		.map(row => ({
			mode: row.mode,
			finance_lender: row.finance_lender,
			amount: row.amount,
			reference_no: row.reference_no || ''
		}))

	// Convert advances to the format expected by backend
	// These will be saved to the advances child table on Sales Invoice
	const advancesData = advances.value
		.filter(adv => adv.allocated_amount > 0)
		.map(adv => ({
			reference_type: adv.reference_type,
			reference_name: adv.reference_name,
			reference_row: adv.reference_row || null,
			remarks: adv.remarks || '',
			advance_amount: adv.advance_amount,
			allocated_amount: adv.allocated_amount,
			ref_exchange_rate: adv.ref_exchange_rate || 1,
		}))

	const paymentData = {
		payments: paymentEntries.value,
		finance_lender_payments: financeLenderPaymentsData,
		advances: advancesData,
		change_amount: changeAmount.value,
		is_partial_payment: isPartial,
		paid_amount: totalPaid.value,
		outstanding_amount: isPartial ? remainingAmount.value : 0,
		sales_team: selectedSalesPersons.value.length > 0 ? selectedSalesPersons.value : null,
		remarks: narration.value?.trim() || null,
		discount_ledger: discountLedgerRows.value.map(row => ({
			discount_ledger: row.discount_ledger,
			actual_discount: row.actual_discount || 0,
			discount: row.discount || 0,
		})),
		idempotency_key: idempotencyKey.value || null,
	}

	console.log('[PaymentDialog] Emitting payment-completed:', paymentData)

	emit("payment-completed", paymentData)

	show.value = false
}

function formatCurrency(amount) {
	return formatCurrencyUtil(Number.parseFloat(amount || 0), props.currency)
}

// Get total amount for a specific payment method
function getMethodTotal(methodName) {
	return paymentEntries.value
		.filter((entry) => entry.mode_of_payment === methodName)
		.reduce((sum, entry) => sum + (entry.amount || 0), 0)
}


// Discount Ledger Methods
// ============================================

function addDiscountLedgerRow() {
	discountLedgerRows.value.push({
		discount_ledger: '',
		discount_ledger_search: '',
		actual_discount: 0,
		discount: 0,
		showDropdown: false,
		accountOptions: [],
	})
}

function removeDiscountLedgerRow(index) {
	discountLedgerRows.value.splice(index, 1)
	emit('update-additional-discount', discountLedgerTotal.value)
}

function handleActualDiscountChange(index) {
	const row = discountLedgerRows.value[index]
	row.discount = parseFloat(((row.actual_discount || 0) / 1.18).toFixed(2))
	emit('update-additional-discount', discountLedgerTotal.value)
}

function showDiscountAccountDropdown(index) {
	const row = discountLedgerRows.value[index]
	row.showDropdown = true
	searchDiscountAccount(index)
}

function hideDiscountAccountDropdown(index) {
	const row = discountLedgerRows.value[index]
	// Delay to allow mousedown on option to fire first
	setTimeout(() => {
		row.showDropdown = false
	}, 200)
}

async function searchDiscountAccount(index) {
	const row = discountLedgerRows.value[index]
	row.showDropdown = true
	if (!props.company) {
		row.accountOptions = []
		return
	}
	const searchTerm = row.discount_ledger_search || ''
	try {
		const result = await searchDiscountAccountResource.submit({
			doctype: 'Account',
			filters: JSON.stringify([
				['custom_is_discount_ledger', '=', 1],
				['company', '=', props.company],
				['name', 'like', `%${searchTerm}%`],
			]),
			fields: JSON.stringify(['name']),
			limit_page_length: 10,
		})
		const data = result?.message || result || []
		row.accountOptions = Array.isArray(data) ? data : []
	} catch (e) {
		row.accountOptions = []
	}
}

function selectDiscountAccount(index, option) {
	const row = discountLedgerRows.value[index]
	row.discount_ledger = option.name
	row.discount_ledger_search = option.name
	row.showDropdown = false
	row.accountOptions = []
}

function clearDiscountAccount(index) {
	const row = discountLedgerRows.value[index]
	row.discount_ledger = ''
	row.discount_ledger_search = ''
	row.accountOptions = []
}

// Watch for dialog open to sync discount ledger rows from parent prop
watch(
	() => props.modelValue,
	(isOpen) => {
		if (isOpen) {
			// Restore rows from parent prop when dialog opens
			if (props.discountLedger && props.discountLedger.length > 0) {
				discountLedgerRows.value = props.discountLedger.map(row => ({
					discount_ledger: row.discount_ledger || '',
					discount_ledger_search: row.discount_ledger || '',
					actual_discount: row.actual_discount || 0,
					discount: row.discount || 0,
					showDropdown: false,
					accountOptions: [],
				}))
			} else {
				discountLedgerRows.value = []
			}
		}
	},
)
</script>