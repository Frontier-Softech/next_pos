# Copyright (c) 2026, POS Next and contributors
# For license information, please see license.txt

"""
Support for ERPNext's standard "Coupon Code" doctype in POS Next.

POS Next has its own "POS Coupon" doctype. Coupons created in ERPNext
(Selling > Coupon Code, backed by a coupon-based Pricing Rule) were invisible
to the POS and could not be applied. These helpers let the POS look them up,
validate them, and turn their Pricing Rule into the same discount shape the POS
already uses for POS Coupons (an additional discount on the invoice).
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate, today


def find_erpnext_coupon(coupon_code):
	"""Return the ERPNext Coupon Code record (as dict) matching the code, or None.

	Matches on coupon_code (case-insensitive under MariaDB collation) and falls
	back to the document name.
	"""
	if not coupon_code or not frappe.db.table_exists("Coupon Code"):
		return None

	coupon_code = coupon_code.strip()
	name = frappe.db.get_value("Coupon Code", {"coupon_code": coupon_code}, "name")
	if not name and frappe.db.exists("Coupon Code", coupon_code):
		name = coupon_code
	if not name:
		return None

	return frappe.db.get_value("Coupon Code", name, "*", as_dict=True)


def get_coupon_pricing_rule(coupon):
	if not coupon or not coupon.get("pricing_rule"):
		return None
	if not frappe.db.exists("Pricing Rule", coupon.pricing_rule):
		return None
	return frappe.get_doc("Pricing Rule", coupon.pricing_rule)


def validate_erpnext_coupon(coupon, customer=None, company=None):
	"""Validate an ERPNext Coupon Code. Returns (error_message or None, pricing_rule)."""
	rule = get_coupon_pricing_rule(coupon)
	if not rule:
		return _("This coupon has no valid Pricing Rule linked"), None

	if rule.disable:
		return _("This coupon's pricing rule is disabled"), rule

	if not rule.selling:
		return _("This coupon's pricing rule is not enabled for selling"), rule

	if company and rule.company and rule.company != company:
		return _("Sorry, this coupon is not valid for this company"), rule

	date = getdate(today())

	if coupon.coupon_type == "Gift Card" and coupon.customer and coupon.customer != customer:
		return _("This Gift Card cannot be used by this customer"), rule

	if coupon.valid_from and getdate(coupon.valid_from) > date:
		return _("Sorry, this coupon code's validity has not started"), rule
	if coupon.valid_upto and getdate(coupon.valid_upto) < date:
		return _("Sorry, this coupon code has expired"), rule
	if coupon.maximum_use and (coupon.used or 0) >= coupon.maximum_use:
		return _("Sorry, this coupon code has been fully redeemed"), rule

	if rule.valid_from and getdate(rule.valid_from) > date:
		return _("Sorry, this coupon's pricing rule is not yet valid"), rule
	if rule.valid_upto and getdate(rule.valid_upto) < date:
		return _("Sorry, this coupon's pricing rule has expired"), rule

	if rule.price_or_product_discount != "Price":
		return _("Free-item (product discount) coupons are not supported in POS"), rule

	if rule.rate_or_discount not in ("Discount Percentage", "Discount Amount", "Rate"):
		return _("Unsupported discount type on this coupon's pricing rule"), rule

	return None, rule


def _parse_items(items):
	if not items:
		return []
	if isinstance(items, str):
		try:
			items = json.loads(items)
		except Exception:
			return []
	return items or []


def _item_matches_rule(item_code, rule, cache):
	apply_on = rule.apply_on or "Transaction"
	if apply_on == "Transaction":
		return True

	info = cache.get(item_code)
	if info is None:
		info = frappe.db.get_value(
			"Item", item_code, ["item_group", "brand", "variant_of"], as_dict=True
		) or frappe._dict()
		cache[item_code] = info

	if apply_on == "Item Code":
		codes = {d.item_code for d in rule.items}
		return item_code in codes or (info.variant_of and info.variant_of in codes)

	if apply_on == "Item Group":
		if not info.item_group:
			return False
		groups = set()
		for d in rule.item_groups:
			groups.add(d.item_group)
			groups.update(frappe.db.get_descendants("Item Group", d.item_group) or [])
		return info.item_group in groups

	if apply_on == "Brand":
		return bool(info.brand) and info.brand in {d.brand for d in rule.brands}

	return False


def calculate_erpnext_coupon_discount(rule, items, subtotal=None):
	"""Calculate the coupon discount per cart line, like ERPNext does.

	The discount is worked out on each eligible line's selling price
	(price_list_rate, i.e. the standard selling price shown in POS, tax
	included when the POS is tax-inclusive), not on the net/base amount.

	`items` is the POS cart in display order: dicts with item_code,
	quantity/qty and price_list_rate/rate.

	Returns dict: {discount, eligible_amount, eligible_qty, lines, message}
	where `lines` has one entry per eligible cart row:
	{index, item_code, discount_percentage, discount_amount}
	(discount_amount is for the whole line).
	"""
	items = _parse_items(items)
	cache = {}
	eligible_amount = 0.0
	eligible_qty = 0.0
	lines = []

	for index, item in enumerate(items):
		item = frappe._dict(item)
		if not item.item_code or item.is_free_item:
			continue
		if not _item_matches_rule(item.item_code, rule, cache):
			continue

		qty = flt(item.quantity if item.quantity is not None else item.qty)
		selling_rate = flt(item.price_list_rate or item.rate)
		if qty <= 0 or selling_rate <= 0:
			continue

		line_base = selling_rate * qty
		eligible_amount += line_base
		eligible_qty += qty

		if rule.rate_or_discount == "Discount Percentage":
			pct = flt(rule.discount_percentage)
			line_discount = line_base * pct / 100
		elif rule.rate_or_discount == "Discount Amount":
			line_discount = min(flt(rule.discount_amount), selling_rate) * qty
			pct = line_discount / line_base * 100
		else:  # Rate
			line_discount = max(selling_rate - flt(rule.rate), 0) * qty
			pct = line_discount / line_base * 100

		lines.append(frappe._dict(
			index=index,
			item_code=item.item_code,
			discount_percentage=flt(pct, 6),
			discount_amount=flt(line_discount, 2),
		))

	def _fail(message):
		return {"discount": 0, "eligible_amount": eligible_amount, "eligible_qty": eligible_qty,
				"lines": [], "message": message}

	if not lines:
		return _fail(_("No items in the cart are eligible for this coupon"))
	if flt(rule.min_qty) and eligible_qty < flt(rule.min_qty):
		return _fail(_("This coupon requires a minimum quantity of {0}").format(flt(rule.min_qty)))
	if flt(rule.max_qty) and eligible_qty > flt(rule.max_qty):
		return _fail(_("This coupon allows a maximum quantity of {0}").format(flt(rule.max_qty)))
	if flt(rule.min_amt) and eligible_amount < flt(rule.min_amt):
		return _fail(_("This coupon requires a minimum purchase of {0}").format(
			frappe.format_value(rule.min_amt, {"fieldtype": "Currency"})))
	if flt(rule.max_amt) and eligible_amount > flt(rule.max_amt):
		return _fail(_("This coupon is only valid up to a purchase of {0}").format(
			frappe.format_value(rule.max_amt, {"fieldtype": "Currency"})))

	return {
		"discount": flt(sum(l.discount_amount for l in lines), 2),
		"eligible_amount": eligible_amount,
		"eligible_qty": eligible_qty,
		"lines": lines,
		"message": None,
	}


def build_pos_coupon_payload(coupon, rule, discount_info=None):
	"""Shape an ERPNext coupon for the POS.

	ERPNext coupons are applied as item-level discounts (mode "item"), so the
	discount shows on each eligible cart line, exactly like a Pricing Rule.
	"""
	discount_info = discount_info or {}
	from pos_next.api.offers import _coupon_applies_to, _coupon_discount_text

	return frappe._dict(
		applies_to=_coupon_applies_to(rule),
		discount_text=_coupon_discount_text(rule=rule),
		name=coupon.name,
		coupon_name=coupon.coupon_name,
		coupon_code=coupon.coupon_code,
		coupon_type=coupon.coupon_type,
		customer=coupon.customer,
		valid_from=coupon.valid_from,
		valid_upto=coupon.valid_upto,
		maximum_use=coupon.maximum_use,
		used=coupon.used,
		company=rule.company,
		pricing_rule=rule.name,
		erpnext_coupon_code=coupon.name,
		source="ERPNext",
		mode="item",
		rate_or_discount=rule.rate_or_discount,
		rule_discount_percentage=flt(rule.discount_percentage),
		rule_discount_amount=flt(rule.discount_amount),
		# Not used as an invoice-level discount; kept for display only
		discount_type="Amount",
		discount_amount=flt(discount_info.get("discount")),
		discount_percentage=0,
		apply_on="Net Total",
		min_amount=0,
		max_amount=0,
		disabled=0,
		calculated_discount=flt(discount_info.get("discount")),
		eligible_amount=flt(discount_info.get("eligible_amount")),
		item_discounts=discount_info.get("lines") or [],
	)


def resolve_invoice_coupon_link(coupon_code):
	"""Return the ERPNext Coupon Code name to store in the invoice's coupon_code Link field.

	Sales Invoice.coupon_code links to ERPNext "Coupon Code". Codes that exist
	only as POS Coupons must not be written there (link validation fails).
	"""
	if not coupon_code:
		return None

	erp = find_erpnext_coupon(coupon_code)
	if erp:
		return erp.name

	if frappe.db.table_exists("POS Coupon"):
		linked = frappe.db.get_value(
			"POS Coupon", {"coupon_code": coupon_code.strip().upper()}, "erpnext_coupon_code"
		)
		if linked and frappe.db.exists("Coupon Code", linked):
			return linked

	return None
