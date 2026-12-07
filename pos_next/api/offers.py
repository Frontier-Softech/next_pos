# -*- coding: utf-8 -*-
# Copyright (c) 2025, POS Next and contributors
# For license information, please see license.txt

"""
Offers API - Fetches and manages promotional offers and pricing rules for POS

This module provides a clean API for retrieving promotional offers from both
Promotional Schemes and standalone Pricing Rules.
"""

from typing import Dict, List, Optional
from dataclasses import dataclass, asdict, field
import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


# ============================================================================
# Constants
# ============================================================================

class DiscountType:
	"""Discount type constants"""
	PRICE = "Price"
	PRODUCT = "Product"


class ApplyOn:
	"""Apply on constants"""
	ITEM_CODE = "Item Code"
	ITEM_GROUP = "Item Group"
	BRAND = "Brand"
	ITEM_CATEGORY = "Item Category"
	TRANSACTION = "Transaction"


class OfferSource:
	"""Offer source constants"""
	PROMOTIONAL_SCHEME = "Promotional Scheme"
	PRICING_RULE = "Pricing Rule"


# ============================================================================
# Data Classes
# ============================================================================

@dataclass
class OfferEligibility:
	"""Eligibility criteria for an offer"""
	items: List[str]
	item_groups: List[str]
	brands: List[str]
	item_categories: List[str]


@dataclass
class Offer:
	"""Structured offer data"""
	name: str
	title: str
	description: str
	apply_on: str
	offer: str
	auto: int
	coupon_based: int
	min_qty: float
	max_qty: float
	min_amt: float
	max_amt: float
	discount_type: Optional[str]
	rate: float
	discount_amount: float
	discount_percentage: float
	valid_from: Optional[str]
	valid_upto: Optional[str]
	source: str
	promotional_scheme: Optional[str]
	promotional_scheme_id: Optional[str]
	eligible_items: List[str]
	eligible_item_groups: List[str]
	eligible_brands: List[str]
	eligible_item_categories: List[str]
	rule_names: List[str] = field(default_factory=list)
	required_product_items: List[str] = field(default_factory=list)
	required_product_item_names: Dict[str, str] = field(default_factory=dict)
	custom_applicable_in_single_item: int = 0

	def to_dict(self) -> Dict:
		"""Convert to dictionary for API response"""
		return asdict(self)


# ============================================================================
# Database Query Helpers
# ============================================================================

class EligibilityFetcher:
	"""Fetches eligibility criteria for pricing rules/schemes in bulk"""

	@staticmethod
	def fetch_all(parent_names: List[str]) -> Dict[str, OfferEligibility]:
		"""
		Fetch all eligibility criteria for given parent names

		Args:
			parent_names: List of pricing rule or scheme names

		Returns:
			Dict mapping parent name to OfferEligibility
		"""
		if not parent_names:
			return {}

		items_map = EligibilityFetcher._fetch_items(parent_names)
		item_groups_map = EligibilityFetcher._fetch_item_groups(parent_names)
		brands_map = EligibilityFetcher._fetch_brands(parent_names)
		categories_map = {}
		if frappe.db.exists("DocType", "Pricing Rule Item Category"):
			for row in frappe.get_all("Pricing Rule Item Category", filters={"parent": ["in", parent_names]}, fields=["parent", "item_category"]):
				categories_map.setdefault(row.parent, []).append(row.item_category)

		# Combine all maps into OfferEligibility objects
		eligibility = {}
		for parent in parent_names:
			eligibility[parent] = OfferEligibility(
				items=items_map.get(parent, []),
				item_groups=item_groups_map.get(parent, []),
				brands=brands_map.get(parent, []),
				item_categories=categories_map.get(parent, [])
			)

		return eligibility

	@staticmethod
	def _fetch_items(parent_names: List[str]) -> Dict[str, List[str]]:
		"""Fetch item codes for given parents"""
		results = frappe.db.sql("""
			SELECT parent, item_code
			FROM `tabPricing Rule Item Code`
			WHERE parent IN %s
		""", [parent_names], as_dict=1)

		items_map = {}
		for row in results:
			items_map.setdefault(row["parent"], []).append(row["item_code"])
		return items_map

	@staticmethod
	def _fetch_item_groups(parent_names: List[str]) -> Dict[str, List[str]]:
		"""Fetch item groups for given parents"""
		results = frappe.db.sql("""
			SELECT parent, item_group
			FROM `tabPricing Rule Item Group`
			WHERE parent IN %s
		""", [parent_names], as_dict=1)

		groups_map = {}
		for row in results:
			groups_map.setdefault(row["parent"], []).append(row["item_group"])
		return groups_map

	@staticmethod
	def _fetch_brands(parent_names: List[str]) -> Dict[str, List[str]]:
		"""Fetch brands for given parents"""
		results = frappe.db.sql("""
			SELECT parent, brand
			FROM `tabPricing Rule Brand`
			WHERE parent IN %s
		""", [parent_names], as_dict=1)

		brands_map = {}
		for row in results:
			brands_map.setdefault(row["parent"], []).append(row["brand"])
		return brands_map


class SlabFetcher:
	"""Fetches discount slabs for promotional schemes"""

	@staticmethod
	def fetch_price_slabs(scheme_names: List[str]) -> Dict[str, Dict]:
		"""Fetch first price discount slab for each scheme"""
		if not scheme_names:
			return {}

		results = frappe.db.sql("""
			SELECT
				parent, min_qty, max_qty, min_amount, max_amount,
				rate_or_discount, rate, discount_amount, discount_percentage,
				apply_multiple_pricing_rules
			FROM `tabPromotional Scheme Price Discount`
			WHERE parent IN %s AND disable = 0
			ORDER BY parent, min_amount ASC, min_qty ASC
		""", [scheme_names], as_dict=1)

		# Take first slab for each parent
		slabs_map = {}
		for slab in results:
			if slab["parent"] not in slabs_map:
				slabs_map[slab["parent"]] = slab

		return slabs_map

	@staticmethod
	def fetch_product_slabs(scheme_names: List[str]) -> Dict[str, Dict]:
		"""Fetch first product discount slab for each scheme"""
		if not scheme_names:
			return {}

		results = frappe.db.sql("""
			SELECT
				parent, min_qty, max_qty, min_amount, max_amount,
				apply_multiple_pricing_rules
			FROM `tabPromotional Scheme Product Discount`
			WHERE parent IN %s AND disable = 0
			ORDER BY parent, min_amount ASC, min_qty ASC
		""", [scheme_names], as_dict=1)

		# Take first slab for each parent
		slabs_map = {}
		for slab in results:
			if slab["parent"] not in slabs_map:
				slabs_map[slab["parent"]] = slab

		return slabs_map


# ============================================================================
# Offer Builders
# ============================================================================

class OfferBuilder:
	"""Builds Offer objects from pricing rules and schemes"""

	@staticmethod
	def build_from_scheme_rule(
		rule: Dict,
		slab: Dict,
		eligibility: OfferEligibility
	) -> Offer:
		"""Build offer from promotional scheme pricing rule"""

		# Determine if auto-apply
		is_auto = 0
		if not rule.get("coupon_code_based"):
			if not slab.get("apply_multiple_pricing_rules"):
				is_auto = 1

		# Extract eligibility based on apply_on
		eligible_items = []
		eligible_item_groups = []
		eligible_brands = []
		eligible_item_categories = []

		if rule["apply_on"] == ApplyOn.ITEM_CODE:
			eligible_items = eligibility.items
		elif rule["apply_on"] == ApplyOn.ITEM_GROUP:
			eligible_item_groups = eligibility.item_groups
		elif rule["apply_on"] == ApplyOn.BRAND:
			eligible_brands = eligibility.brands
		elif rule["apply_on"] == ApplyOn.ITEM_CATEGORY:
			eligible_item_categories = eligibility.item_categories

		# Determine offer type
		is_price_discount = rule.get("price_or_product_discount") == DiscountType.PRICE
		discount_method = slab.get("rate_or_discount") if is_price_discount else None

		return Offer(
			name=rule["name"],
			title=rule.get("title") or rule.get("promotional_scheme") or rule["name"],
			description=rule.get("title") or rule.get("promotional_scheme"),
			apply_on=rule["apply_on"],
			offer="Item Price" if is_price_discount else "Give Product",
			auto=is_auto,
			coupon_based=1 if rule.get("coupon_code_based") else 0,
			min_qty=flt(slab.get("min_qty", 0)),
			max_qty=flt(slab.get("max_qty", 0)),
			min_amt=flt(slab.get("min_amount", 0)),
			max_amt=flt(slab.get("max_amount", 0)),
			discount_type=slab.get("rate_or_discount") if is_price_discount else None,
			rate=flt(slab.get("rate", 0)) if discount_method == "Rate" else 0,
			discount_amount=flt(slab.get("discount_amount", 0)) if discount_method == "Discount Amount" else 0,
			discount_percentage=flt(slab.get("discount_percentage", 0)) if discount_method == "Discount Percentage" else 0,
			valid_from=rule.get("valid_from"),
			valid_upto=rule.get("valid_upto"),
			source=OfferSource.PROMOTIONAL_SCHEME,
			promotional_scheme=rule.get("promotional_scheme"),
			promotional_scheme_id=rule.get("promotional_scheme_id"),
			eligible_items=eligible_items,
			eligible_item_groups=eligible_item_groups,
			eligible_brands=eligible_brands,
			eligible_item_categories=eligible_item_categories
		)

	@staticmethod
	def build_from_standalone_rule(
		rule: Dict,
		eligibility: OfferEligibility
	) -> Offer:
		"""Build offer from standalone pricing rule"""

		# Standalone rules auto-apply unless coupon-based
		is_auto = 0 if rule.get("coupon_code_based") else 1

		# Extract eligibility based on apply_on
		eligible_items = []
		eligible_item_groups = []
		eligible_brands = []
		eligible_item_categories = []

		if rule["apply_on"] == ApplyOn.ITEM_CODE:
			eligible_items = eligibility.items
		elif rule["apply_on"] == ApplyOn.ITEM_GROUP:
			eligible_item_groups = eligibility.item_groups
		elif rule["apply_on"] == ApplyOn.BRAND:
			eligible_brands = eligibility.brands

		if rule["apply_on"] == ApplyOn.ITEM_CATEGORY:
			eligible_item_categories = eligibility.item_categories

		discount_method = rule.get("rate_or_discount")

		return Offer(
			name=rule["name"],
			title=rule.get("title") or rule["name"],
			description=rule.get("title") or f"Pricing Rule: {rule['name']}",
			apply_on=rule["apply_on"],
			offer="Item Price",
			auto=is_auto,
			coupon_based=1 if rule.get("coupon_code_based") else 0,
			min_qty=flt(rule.get("min_qty", 0)),
			max_qty=flt(rule.get("max_qty", 0)),
			min_amt=flt(rule.get("min_amt", 0)),
			max_amt=flt(rule.get("max_amt", 0)),
			discount_type=rule.get("rate_or_discount"),
			rate=flt(rule.get("rate", 0)) if discount_method == "Rate" else 0,
			discount_amount=flt(rule.get("discount_amount", 0)) if discount_method == "Discount Amount" else 0,
			discount_percentage=flt(rule.get("discount_percentage", 0)) if discount_method == "Discount Percentage" else 0,
			valid_from=rule.get("valid_from"),
			valid_upto=rule.get("valid_upto"),
			source=OfferSource.PRICING_RULE,
			promotional_scheme=None,
			promotional_scheme_id=None,
			eligible_items=eligible_items,
			eligible_item_groups=eligible_item_groups,
			eligible_brands=eligible_brands,
			eligible_item_categories=eligible_item_categories
		)


# ============================================================================
# Main API Functions
# ============================================================================

@frappe.whitelist()
def get_offers(pos_profile: str) -> List[Dict]:
	"""
	Fetch all auto-applicable offers for the POS profile

	Args:
		pos_profile: POS Profile name

	Returns:
		List of offer dictionaries
	"""
	try:
		profile = frappe.get_doc("POS Profile", pos_profile)
		date = nowdate()

		offers = []

		# Get offers from POS Offer doctype (custom)
		pos_offers = _get_pos_offer_records(profile.company, pos_profile, date)
		offers.extend(pos_offers)

		# Get offers from promotional schemes
		scheme_offers = _get_promotional_scheme_offers(profile.company, date)
		offers.extend(scheme_offers)

		# Get standalone pricing rule offers
		standalone_offers = _get_standalone_pricing_rule_offers(profile.company, date)
		offers.extend(standalone_offers)

		return [offer.to_dict() for offer in offers]

	except Exception as e:
		frappe.log_error(f"Error fetching offers: {str(e)}", "Offers API")
		return []


def _get_pos_offer_records(company: str, pos_profile: str, date: str) -> List[Offer]:
	"""Fetch offers from the POS Offer doctype"""
	rows = frappe.db.sql("""
		SELECT
			name, title, description, disable, apply_on, offer,
			company, pos_profile, item, item_group, brand, item_category,
			valid_from, valid_upto, coupon_based, auto,
			min_qty, max_qty, min_amt, max_amt,
			discount_type, rate, discount_amount, discount_percentage
		FROM `tabPOS Offer`
		WHERE
			disable = 0
			AND company = %(company)s
			AND (pos_profile IS NULL OR pos_profile = '' OR pos_profile = %(pos_profile)s)
			AND (valid_from IS NULL OR valid_from <= %(date)s)
			AND (valid_upto IS NULL OR valid_upto >= %(date)s)
		ORDER BY name
	""", {"company": company, "pos_profile": pos_profile, "date": date}, as_dict=1)

	offers = []
	for row in rows:
		apply_on = row.get("apply_on") or "Transaction"

		eligible_items = [row["item"]] if apply_on == ApplyOn.ITEM_CODE and row.get("item") else []
		eligible_item_groups = [row["item_group"]] if apply_on == ApplyOn.ITEM_GROUP and row.get("item_group") else []
		eligible_brands = [row["brand"]] if apply_on == ApplyOn.BRAND and row.get("brand") else []
		eligible_item_categories = [row["item_category"]] if apply_on == ApplyOn.ITEM_CATEGORY and row.get("item_category") else []

		# Map discount_type field to rate_or_discount style for frontend
		discount_type = row.get("discount_type") or "Discount Percentage"

		offer = Offer(
			name=row["name"],
			title=row.get("title") or row["name"],
			description=row.get("description") or "",
			apply_on=apply_on,
			offer=row.get("offer") or "Item Price",
			auto=1 if row.get("auto") else 0,
			coupon_based=1 if row.get("coupon_based") else 0,
			min_qty=flt(row.get("min_qty", 0)),
			max_qty=flt(row.get("max_qty", 0)),
			min_amt=flt(row.get("min_amt", 0)),
			max_amt=flt(row.get("max_amt", 0)),
			discount_type=discount_type,
			rate=flt(row.get("rate", 0)),
			discount_amount=flt(row.get("discount_amount", 0)),
			discount_percentage=flt(row.get("discount_percentage", 0)),
			valid_from=str(row["valid_from"]) if row.get("valid_from") else None,
			valid_upto=str(row["valid_upto"]) if row.get("valid_upto") else None,
			source="POS Offer",
			promotional_scheme=None,
			promotional_scheme_id=None,
			eligible_items=eligible_items,
			eligible_item_groups=eligible_item_groups,
			eligible_brands=eligible_brands,
			eligible_item_categories=eligible_item_categories,
		)
		offers.append(offer)

	return offers


def _get_promotional_scheme_offers(company: str, date: str) -> List[Offer]:
	"""Fetch offers from promotional schemes"""

	# Fetch pricing rules linked to promotional schemes
	pricing_rules = frappe.db.sql("""
		SELECT
			name, title, apply_on, selling, promotional_scheme,
			promotional_scheme_id, coupon_code_based,
			price_or_product_discount, free_item, priority, valid_from, valid_upto
		FROM `tabPricing Rule`
		WHERE
			disable = 0
			AND selling = 1
			AND promotional_scheme IS NOT NULL
			AND company = %(company)s
			AND (valid_from IS NULL OR valid_from <= %(date)s)
			AND (valid_upto IS NULL OR valid_upto >= %(date)s)
		ORDER BY priority DESC, name
	""", {"company": company, "date": date}, as_dict=1)

	if not pricing_rules:
		return []

	# Ignore generated rules left behind after a Promotional Scheme slab was deleted.
	active_slab_ids = {
		row.name
		for doctype in ("Promotional Scheme Price Discount", "Promotional Scheme Product Discount")
		for row in frappe.get_all(doctype, filters={"disable": 0}, fields=["name"])
	}
	pricing_rules = [
		rule for rule in pricing_rules
		if rule.get("promotional_scheme_id") in active_slab_ids
	]
	if not pricing_rules:
		return []

	# Get unique scheme names
	scheme_names = list({rule["promotional_scheme"] for rule in pricing_rules})

	# Fetch all slabs and eligibility in batch
	price_slabs = SlabFetcher.fetch_price_slabs(scheme_names)
	product_slabs = SlabFetcher.fetch_product_slabs(scheme_names)
	eligibility_map = EligibilityFetcher.fetch_all(scheme_names)
	single_item_map = {
		row.name: int(row.custom_applicable_in_single_item or 0)
		for row in frappe.get_all(
			"Promotional Scheme",
			filters={"name": ["in", scheme_names]},
			fields=["name", "custom_applicable_in_single_item"],
		)
	}

	# A Promotional Scheme is one selectable unit even though ERPNext creates
	# separate generated rules for its price and product discount slabs.
	product_codes = list({rule.get("free_item") for rule in pricing_rules if rule.get("free_item")})
	product_names = {
		row.name: row.item_name
		for row in frappe.get_all(
			"Item", filters={"name": ["in", product_codes]}, fields=["name", "item_name"]
		)
	} if product_codes else {}
	offers = []
	for scheme_name in scheme_names:
		scheme_rules = [rule for rule in pricing_rules if rule["promotional_scheme"] == scheme_name]
		built_rules = []
		for rule in scheme_rules:
			slab = (price_slabs if rule.get("price_or_product_discount") == DiscountType.PRICE else product_slabs).get(scheme_name)
			if not slab:
				continue
			eligibility = eligibility_map.get(scheme_name, OfferEligibility([], [], [], []))
			built_rules.append(OfferBuilder.build_from_scheme_rule(rule, slab, eligibility))

		if not built_rules:
			continue
		# Prefer the price rule for the summary discount shown in the dialog.
		offer = next((item for item in built_rules if item.discount_amount or item.discount_percentage or item.rate), built_rules[0])
		offer.name = scheme_name
		offer.title = scheme_name
		offer.description = f"Promotional Scheme: {scheme_name}"
		offer.offer = "Promotion" if len(built_rules) > 1 else offer.offer
		offer.rule_names = [rule["name"] for rule in scheme_rules]
		offer.required_product_items = list({
			rule["free_item"] for rule in scheme_rules
			if rule.get("price_or_product_discount") == DiscountType.PRODUCT and rule.get("free_item")
		})
		offer.coupon_based = 0
		offer.required_product_item_names = {
			code: product_names.get(code) or code for code in offer.required_product_items
		}
		offer.custom_applicable_in_single_item = single_item_map.get(scheme_name, 0)
		offers.append(offer)

	return offers


def _get_standalone_pricing_rule_offers(company: str, date: str) -> List[Offer]:
	"""Fetch offers from standalone pricing rules"""

	# Fetch standalone pricing rules (not linked to schemes)
	pricing_rules = frappe.db.sql("""
		SELECT
			name, title, apply_on, selling,
			coupon_code_based, price_or_product_discount,
			rate_or_discount, rate, discount_amount, discount_percentage,
			min_qty, max_qty, min_amt, max_amt,
			priority, valid_from, valid_upto
		FROM `tabPricing Rule`
		WHERE
			disable = 0
			AND selling = 1
			AND promotional_scheme IS NULL
			AND company = %(company)s
			AND (valid_from IS NULL OR valid_from <= %(date)s)
			AND (valid_upto IS NULL OR valid_upto >= %(date)s)
			AND price_or_product_discount = %(discount_type)s
		ORDER BY priority DESC, name
	""", {"company": company, "date": date, "discount_type": DiscountType.PRICE}, as_dict=1)

	if not pricing_rules:
		return []

	# Get rule names
	rule_names = [rule["name"] for rule in pricing_rules]

	# Fetch eligibility in batch
	eligibility_map = EligibilityFetcher.fetch_all(rule_names)

	# Build offers
	offers = []
	for rule in pricing_rules:
		eligibility = eligibility_map.get(rule["name"], OfferEligibility([], [], [], []))
		offer = OfferBuilder.build_from_standalone_rule(rule, eligibility)
		offers.append(offer)

	return offers


# ============================================================================
# Coupon Functions
# ============================================================================

@frappe.whitelist()
def get_active_coupons(customer: str, company: str) -> List[Dict]:
	"""Get active gift card coupons for a customer (POS Coupons and ERPNext Coupon Codes)"""
	coupons = []

	if frappe.db.table_exists("POS Coupon"):
		coupons = frappe.get_all(
			"POS Coupon",
			filters={
				"company": company,
				"coupon_type": "Gift Card",
				"customer": customer,
				"used": 0,
			},
			fields=["name", "coupon_code", "coupon_name", "valid_from", "valid_upto"],
		)

	# ERPNext Coupon Codes (Gift Cards assigned to this customer)
	if customer and frappe.db.table_exists("Coupon Code"):
		from pos_next.api.erpnext_coupons import validate_erpnext_coupon

		seen = {c.coupon_code for c in coupons}
		erp_coupons = frappe.get_all(
			"Coupon Code",
			filters={"coupon_type": "Gift Card", "customer": customer},
			fields=["*"],
		)
		for c in erp_coupons:
			if c.coupon_code in seen:
				continue
			error, _rule = validate_erpnext_coupon(c, customer=customer, company=company)
			if error:
				continue
			coupons.append(frappe._dict(
				name=c.name,
				coupon_code=c.coupon_code,
				coupon_name=c.coupon_name,
				valid_from=c.valid_from,
				valid_upto=c.valid_upto,
				source="ERPNext",
			))

	return coupons


@frappe.whitelist()
def validate_coupon(coupon_code: str, customer: str, company: str, items=None, subtotal=None) -> Dict:
	"""Validate a coupon code and return its details.

	Looks in POS Coupon first, then in ERPNext's Coupon Code doctype.
	`items` (the POS cart) is used to compute the discount for ERPNext
	coupons whose Pricing Rule targets specific items / groups / brands.
	"""
	coupon_code = (coupon_code or "").strip()
	if not coupon_code:
		return {"valid": False, "message": _("Please enter a coupon code")}

	date = getdate()

	coupon = None
	if frappe.db.table_exists("POS Coupon"):
		coupon = frappe.db.get_value(
			"POS Coupon",
			{"coupon_code": coupon_code, "company": company},
			["*"],
			as_dict=1
		)

	if not coupon:
		return _validate_erpnext_coupon_for_pos(coupon_code, customer, company, items, subtotal)

	# POS Coupon that mirrors an ERPNext Coupon Code: use the ERPNext coupon
	# (item-level discount from its Pricing Rule) instead of a whole-bill discount.
	if not coupon.disabled and coupon.get("erpnext_coupon_code") and frappe.db.exists(
		"Coupon Code", coupon.erpnext_coupon_code
	):
		return _validate_erpnext_coupon_for_pos(
			coupon.erpnext_coupon_code, customer, company, items, subtotal
		)

	if coupon.disabled:
		return {"valid": False, "message": _("This coupon is disabled")}

	# Check usage limits
	if coupon.coupon_type == "Gift Card":
		if coupon.used:
			return {"valid": False, "message": _("This gift card has already been used")}
	else:
		# Promotional coupons
		if coupon.maximum_use > 0 and coupon.used >= coupon.maximum_use:
			return {"valid": False, "message": _("This coupon has reached its usage limit")}

	# Check validity dates
	if coupon.valid_from and coupon.valid_from > date:
		return {"valid": False, "message": _("This coupon is not yet valid")}

	if coupon.valid_upto and coupon.valid_upto < date:
		return {"valid": False, "message": _("This coupon has expired")}

	# Check customer restriction
	if coupon.customer and coupon.customer != customer:
		return {"valid": False, "message": _("This coupon is not valid for this customer")}

	return {
		"valid": True,
		"coupon": coupon
	}


def _validate_erpnext_coupon_for_pos(coupon_code, customer, company, items=None, subtotal=None):
	"""Validate an ERPNext Coupon Code and return it in POS Coupon shape."""
	from pos_next.api.erpnext_coupons import (
		build_pos_coupon_payload,
		calculate_erpnext_coupon_discount,
		find_erpnext_coupon,
		validate_erpnext_coupon,
	)

	erp_coupon = find_erpnext_coupon(coupon_code)
	if not erp_coupon:
		return {"valid": False, "message": _("Invalid coupon code")}

	error, rule = validate_erpnext_coupon(erp_coupon, customer=customer, company=company)
	if error:
		return {"valid": False, "message": error}

	discount_info = calculate_erpnext_coupon_discount(
		rule, items, subtotal=flt(subtotal) if subtotal is not None else None
	)
	if discount_info.get("message"):
		return {"valid": False, "message": discount_info["message"]}

	return {
		"valid": True,
		"coupon": build_pos_coupon_payload(erp_coupon, rule, discount_info),
	}


def _coupon_applies_to(rule):
	"""Human label for what an ERPNext coupon's Pricing Rule applies to."""
	apply_on = rule.apply_on or "Transaction"
	if apply_on == "Item Code":
		names = [
			frappe.get_cached_value("Item", d.item_code, "item_name") or d.item_code
			for d in rule.items
		]
	elif apply_on == "Item Group":
		names = [d.item_group for d in rule.item_groups]
	elif apply_on == "Brand":
		names = [d.brand for d in rule.brands]
	else:
		names = []
	names = [n for n in names if n]
	if not names:
		return _("All Items")
	if len(names) > 2:
		return _("{0}, {1} +{2} more").format(names[0], names[1], len(names) - 2)
	return ", ".join(names)


def _coupon_discount_text(rule=None, pos_coupon=None):
	if rule:
		if rule.rate_or_discount == "Discount Percentage":
			return _("{0}% off").format(f"{flt(rule.discount_percentage):g}")
		if rule.rate_or_discount == "Discount Amount":
			return _("{0} off per unit").format(frappe.format_value(rule.discount_amount, {"fieldtype": "Currency"}))
		if rule.rate_or_discount == "Rate":
			return _("Special price {0}").format(frappe.format_value(rule.rate, {"fieldtype": "Currency"}))
	if pos_coupon:
		if pos_coupon.discount_type == "Percentage":
			return _("{0}% off").format(f"{flt(pos_coupon.discount_percentage):g}")
		return _("{0} off").format(frappe.format_value(pos_coupon.discount_amount, {"fieldtype": "Currency"}))
	return ""


@frappe.whitelist()
def get_available_coupons(customer=None, company=None, pos_profile=None, items=None):
	"""Coupons this customer can use right now (POS Coupons + ERPNext Coupon Codes).

	Each entry has `applies_to` (item / item group / brand names, or "All Items"),
	`discount_text`, and `eligible` (whether the given cart has qualifying items).
	"""
	from pos_next.api.erpnext_coupons import (
		calculate_erpnext_coupon_discount,
		validate_erpnext_coupon,
	)

	if not company and pos_profile:
		company = frappe.db.get_value("POS Profile", pos_profile, "company")

	has_items = bool(items and items not in ("[]", []))
	result = []
	seen = set()

	# ERPNext Coupon Codes: general promotional ones + gift cards for this customer
	if frappe.db.table_exists("Coupon Code"):
		erp_coupons = frappe.get_all("Coupon Code", fields=["*"], order_by="modified desc")
		for c in erp_coupons:
			if c.customer and c.customer != customer:
				continue
			error, rule = validate_erpnext_coupon(c, customer=customer, company=company)
			if error:
				continue
			eligible = None
			discount = 0
			if has_items:
				info = calculate_erpnext_coupon_discount(rule, items)
				eligible = not info.get("message")
				discount = info.get("discount") or 0
			seen.add((c.coupon_code or "").upper())
			result.append(frappe._dict(
				name=c.name,
				coupon_code=c.coupon_code,
				coupon_name=c.coupon_name,
				coupon_type=c.coupon_type,
				customer=c.customer,
				valid_upto=c.valid_upto,
				source="ERPNext",
				applies_to=_coupon_applies_to(rule),
				discount_text=_coupon_discount_text(rule=rule),
				eligible=eligible,
				discount=discount,
			))

	# POS Coupons
	if frappe.db.table_exists("POS Coupon"):
		date = getdate()
		filters = {"disabled": 0}
		if company:
			filters["company"] = company
		for c in frappe.get_all("POS Coupon", filters=filters, fields=["*"], order_by="modified desc"):
			if (c.coupon_code or "").upper() in seen:
				continue
			if c.customer and c.customer != customer:
				continue
			if c.coupon_type == "Gift Card" and (not c.customer or c.used):
				continue
			if c.maximum_use and (c.used or 0) >= c.maximum_use:
				continue
			if (c.valid_from and getdate(c.valid_from) > date) or (c.valid_upto and getdate(c.valid_upto) < date):
				continue
			result.append(frappe._dict(
				name=c.name,
				coupon_code=c.coupon_code,
				coupon_name=c.coupon_name,
				coupon_type=c.coupon_type,
				customer=c.customer,
				valid_upto=c.valid_upto,
				source="POS",
				applies_to=_("Whole Bill"),
				discount_text=_coupon_discount_text(pos_coupon=c),
				eligible=None if not has_items else True,
				discount=0,
			))

	return result
