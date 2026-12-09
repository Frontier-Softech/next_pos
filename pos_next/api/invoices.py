# -*- coding: utf-8 -*-
# Copyright (c) 2025, BrainWise and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import json
import frappe
from frappe import _
from frappe.utils import flt, cint, nowdate, nowtime, get_datetime, cstr
from erpnext.stock.doctype.batch.batch import get_batch_qty, get_batch_no
from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

try:
    from erpnext.accounts.doctype.pricing_rule.pricing_rule import (
        apply_pricing_rule as erpnext_apply_pricing_rule,
    )
    from erpnext.accounts.doctype.pricing_rule.utils import (
        get_applied_pricing_rules as erpnext_get_applied_pricing_rules,
    )
except Exception:  # pragma: no cover - ERPNext not installed in some environments
    erpnext_apply_pricing_rule = None
    erpnext_get_applied_pricing_rules = None


# ==========================================
# Helper Functions
# ==========================================


def populate_pos_pricing_rule_details(invoice_doc):
    """Record cart-applied Pricing Rules without recalculating POS prices."""
    item_rules = []
    applied_item_rules = invoice_doc.flags.pos_applied_item_rules or []
    for index, item in enumerate(invoice_doc.get("items", [])):
        rules = applied_item_rules[index] if index < len(applied_item_rules) else []
        if isinstance(rules, str):
            rules = json.loads(rules) if rules.startswith("[") else [rules]
        item_rules.append((item, list(dict.fromkeys(rules))))

    rule_names = list({rule for _, rules in item_rules for rule in rules})
    valid_rules = {
        row.name: row for row in frappe.get_all(
            "Pricing Rule",
            filters={"name": ["in", rule_names]},
            fields=["name", "price_or_product_discount", "free_item", "same_item"],
        )
    } if rule_names else {}
    desired = []
    for item, rules in item_rules:
        # POS Offers also use cart pricing_rules, but are not Pricing Rule links.
        rules = [rule for rule in rules if rule in valid_rules]
        for rule in rules:
            details = valid_rules[rule]
            # ERPNext reports all earned product rules on the trigger item,
            # even when their products are absent. Record only the product
            # row that actually received the promotion in the POS cart.
            if details.price_or_product_discount == "Product":
                if not item.get("is_free_item"):
                    continue
                if not details.same_item and details.free_item != item.item_code:
                    continue
            desired.append({
                "pricing_rule": rule,
                "item_code": item.item_code,
                "child_docname": item.name,
                "rule_applied": 1,
            })

    # This runs on every validate (insert, then again on submit), after ERPNext
    # has emptied the table in set_missing_item_details. Appending fresh rows
    # gives them new names, so the activity log shows "removed 1 row / added
    # 1 row" for the same rule. Reuse the saved rows' names instead, so an
    # unchanged rule stays the same row.
    def _key(row):
        return (row.get("pricing_rule"), row.get("item_code"), row.get("child_docname"))

    current = invoice_doc.get("pricing_rules", [])
    if [_key(row) for row in current] == [_key(row) for row in desired]:
        return

    saved_rows = {}
    if not invoice_doc.is_new():
        before = invoice_doc.get_doc_before_save()
        for row in (before.get("pricing_rules", []) if before else []):
            saved_rows.setdefault(_key(row), row)

    invoice_doc.set("pricing_rules", [])
    for row in desired:
        saved = saved_rows.pop(_key(row), None)
        if saved:
            row = dict(row, name=saved.name, creation=saved.creation, owner=saved.owner)
        invoice_doc.append("pricing_rules", row)


def get_payment_account(mode_of_payment, company):
    """
    Get account for mode of payment.
    Tries multiple fallback methods to find a suitable account.
    """
    # Try 1: Mode of Payment Account table
    account = frappe.db.get_value(
        "Mode of Payment Account",
        {"parent": mode_of_payment, "company": company},
        "default_account",
    )
    if account:
        return {"account": account}

    # Try 2: POS Payment Method from POS Profile
    account = frappe.db.sql(
        """
		SELECT ppm.default_account
		FROM `tabPOS Payment Method` ppm
		INNER JOIN `tabPOS Profile` pp ON ppm.parent = pp.name
		WHERE ppm.mode_of_payment = %s
		AND pp.company = %s
		AND ppm.default_account IS NOT NULL
		LIMIT 1
	""",
        (mode_of_payment, company),
        as_dict=1,
    )

    if account and account[0].default_account:
        return {"account": account[0].default_account}

    # Try 3: Company default cash account (for cash payments)
    if "cash" in mode_of_payment.lower():
        account = frappe.get_value("Company", company, "default_cash_account")
        if account:
            return {"account": account}

    # Try 4: Company default bank account
    account = frappe.get_value("Company", company, "default_bank_account")
    if account:
        return {"account": account}

    # Try 5: Any Cash/Bank account for the company
    account = frappe.db.get_value(
        "Account",
        {"company": company, "account_type": ["in", ["Cash", "Bank"]], "is_group": 0},
        "name",
    )
    if account:
        return {"account": account}

    # No account found - throw error
    frappe.throw(
        _(
            "Please set default Cash or Bank account in Mode of Payment {0} or set default accounts in Company {1}"
        ).format(mode_of_payment, company),
        title=_("Missing Account"),
    )


# ==========================================
# Stock Validation Functions
# ==========================================


def _get_available_stock(item):
    """Return available stock qty for an item row."""
    warehouse = item.get("warehouse")
    batch_no = item.get("batch_no")
    item_code = item.get("item_code")

    if not item_code or not warehouse:
        return 0

    if batch_no:
        return get_batch_qty(batch_no, warehouse) or 0

    # Get stock from Bin
    bin_qty = frappe.db.get_value(
        "Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
    )
    return flt(bin_qty) or 0


def _collect_stock_errors(items):
    """Return list of items exceeding available stock."""
    errors = []
    for d in items:
        if flt(d.get("qty")) < 0:
            continue

        available = _get_available_stock(d)
        requested = flt(
            d.get("stock_qty")
            or (flt(d.get("qty")) * flt(d.get("conversion_factor") or 1))
        )

        if requested > available:
            errors.append(
                {
                    "item_code": d.get("item_code"),
                    "warehouse": d.get("warehouse"),
                    "requested_qty": requested,
                    "available_qty": available,
                }
            )

    return errors


def _should_block(pos_profile):
    """Stock blocking is disabled — stock control is managed per-item via item settings."""
    return False


def _validate_stock_on_invoice(invoice_doc):
    """Validate stock availability before submission."""
    if invoice_doc.doctype == "Sales Invoice" and not cint(
        getattr(invoice_doc, "update_stock", 0)
    ):
        return

    # Collect all stock items to check
    items_to_check = [d.as_dict() for d in invoice_doc.items if d.get("is_stock_item")]

    # Include packed items if present
    if hasattr(invoice_doc, "packed_items"):
        items_to_check.extend([d.as_dict() for d in invoice_doc.packed_items])

    # Check for stock errors
    errors = _collect_stock_errors(items_to_check)

    # Throw error if stock insufficient and blocking is enabled
    if errors and _should_block(invoice_doc.pos_profile):
        frappe.throw(frappe.as_json({"errors": errors}), frappe.ValidationError)


def _auto_set_return_batches(invoice_doc):
    """Assign batch numbers for return invoices without a source invoice.

    When an item requires a batch number, this function allocates the first
    available batch in FIFO order. If no batches exist in the selected
    warehouse, an informative error is raised.
    """
    if not invoice_doc.is_return or invoice_doc.get("return_against"):
        return

    for d in invoice_doc.items:
        if not d.get("item_code") or not d.get("warehouse"):
            continue

        has_batch = frappe.db.get_value("Item", d.item_code, "has_batch_no")
        if has_batch and not d.get("batch_no"):
            batch_list = (
                get_batch_qty(item_code=d.item_code, warehouse=d.warehouse) or []
            )
            batch_list = [b for b in batch_list if flt(b.get("qty")) > 0]

            if batch_list:
                # FIFO: batches are already sorted by posting/expiry in ERPNext
                d.batch_no = batch_list[0].get("batch_no")
            else:
                frappe.throw(
                    _("No batches available in {0} for {1}.").format(
                        d.warehouse, d.item_code
                    )
                )


# ==========================================
# Validation Functions
# ==========================================


@frappe.whitelist()
def validate_cart_items(items, pos_profile=None):
    """Validate cart items for available stock.

    Returns a list of item dicts where requested quantity exceeds availability.
    This can be used on the front-end for pre-submission checks.
    """
    if isinstance(items, str):
        items = json.loads(items)

    if pos_profile and not frappe.db.exists("POS Profile", pos_profile):
        pos_profile = None

    if not _should_block(pos_profile):
        return []

    errors = _collect_stock_errors(items)
    if not errors:
        return []

    return errors


@frappe.whitelist()
def validate_return_items(original_invoice_name, return_items, doctype="Sales Invoice"):
    """Ensure that return items do not exceed the quantity from the original invoice."""
    original_invoice = frappe.get_doc(doctype, original_invoice_name)
    original_item_qty = {}

    for item in original_invoice.items:
        original_item_qty[item.item_code] = (
            original_item_qty.get(item.item_code, 0) + item.qty
        )

    # Get all returned items from this invoice
    returned_items = frappe.get_all(
        doctype,
        filters={
            "return_against": original_invoice_name,
            "docstatus": 1,
            "is_return": 1,
        },
        fields=["name"],
    )

    for returned_invoice in returned_items:
        ret_doc = frappe.get_doc(doctype, returned_invoice.name)
        for item in ret_doc.items:
            if item.item_code in original_item_qty:
                original_item_qty[item.item_code] -= abs(item.qty)

    # Validate new return items
    for item in return_items:
        item_code = item.get("item_code")
        return_qty = abs(item.get("qty", 0))
        if item_code in original_item_qty and return_qty > original_item_qty[item_code]:
            return {
                "valid": False,
                "message": _(
                    "You are trying to return more quantity for item {0} than was sold."
                ).format(item_code),
            }

    return {"valid": True}


# ==========================================
# Invoice Management (Two-Step Flow)
# ==========================================


@frappe.whitelist()
def update_invoice(data):
    """Create or update invoice draft (Step 1)."""
    try:
        data = json.loads(data) if isinstance(data, str) else data

        pos_profile = data.get("pos_profile")
        doctype = "Sales Invoice"

        # Ensure the document type is set
        data.setdefault("doctype", doctype)

        # Create or update invoice
        if data.get("name") and frappe.db.exists(doctype, data.get("name")):
            invoice_doc = frappe.get_doc(doctype, data.get("name"))
            invoice_doc.update(data)
        else:
            # If name was set but doc no longer exists (e.g. deleted after a failed submit),
            # clear the name so Frappe generates a fresh one via the naming series.
            data.pop("name", None)
            invoice_doc = frappe.get_doc(data)

        pos_profile_doc = None
        if pos_profile:
            try:
                pos_profile_doc = frappe.get_cached_doc("POS Profile", pos_profile)
            except Exception as profile_err:
                frappe.throw(_("Unable to load POS Profile {0}").format(pos_profile))

            invoice_doc.pos_profile = pos_profile

            if pos_profile_doc.company and not invoice_doc.get("company"):
                invoice_doc.company = pos_profile_doc.company
            if pos_profile_doc.currency and not invoice_doc.get("currency"):
                invoice_doc.currency = pos_profile_doc.currency

            # Copy accounting dimensions from POS Profile
            if hasattr(pos_profile_doc, "branch") and pos_profile_doc.branch:
                invoice_doc.branch = pos_profile_doc.branch
                # Also set branch on all items for GL entries
                for item in invoice_doc.get("items", []):
                    item.branch = pos_profile_doc.branch

        company = invoice_doc.get("company") or (
            pos_profile_doc.company if pos_profile_doc else None
        )

        if company and invoice_doc.get("payments"):
            for payment in invoice_doc.payments:
                if payment.mode_of_payment and not payment.get("account"):
                    try:
                        account_info = get_payment_account(
                            payment.mode_of_payment, company
                        )
                        payment.account = account_info.get("account")
                    except Exception:
                        pass  # Will be handled during save

        # Validate return items if this is a return invoice
        if (data.get("is_return") or invoice_doc.is_return) and invoice_doc.get(
            "return_against"
        ):
            validation = validate_return_items(
                invoice_doc.return_against,
                [d.as_dict() for d in invoice_doc.items],
                doctype=invoice_doc.doctype,
            )
            if not validation.get("valid"):
                frappe.throw(validation.get("message"))

        # Ensure customer exists
        customer_name = invoice_doc.get("customer")
        if customer_name and not frappe.db.exists("Customer", customer_name):
            try:
                cust = frappe.get_doc(
                    {
                        "doctype": "Customer",
                        "customer_name": customer_name,
                        "customer_group": "All Customer Groups",
                        "territory": "All Territories",
                        "customer_type": "Individual",
                    }
                )
                cust.flags.ignore_permissions = True
                cust.insert()
                invoice_doc.customer = cust.name
                invoice_doc.customer_name = cust.customer_name
            except Exception as e:
                frappe.log_error(f"Failed to create customer {customer_name}: {e}")

        # Disable automatic pricing rules (we handle discounts manually from POS)
        invoice_doc.ignore_pricing_rule = 1
        invoice_doc.flags.ignore_pricing_rule = True

        # ========================================================================
        # DISCOUNT CALCULATION - CRITICAL LOGIC
        # ========================================================================
        # Problem: Frontend sends rate (discounted) and discount_percentage
        # Solution: Reverse-calculate price_list_rate (original price) to avoid double discount
        #
        # Formula: rate = price_list_rate * (1 - discount_percentage/100)
        # Reverse: price_list_rate = rate / (1 - discount_percentage/100)
        # ========================================================================
        for item in invoice_doc.get("items", []):
            item_rate = flt(item.rate or 0)
            discount_pct = flt(item.discount_percentage or 0)

            # Remove frontend-calculated tax amounts - let ERPNext/India Compliance calculate them
            # This prevents GST validation errors from India Compliance
            if hasattr(item, 'tax_amount'):
                delattr(item, 'tax_amount')
            if hasattr(item, 'cgst_amount'):
                delattr(item, 'cgst_amount')
            if hasattr(item, 'sgst_amount'):
                delattr(item, 'sgst_amount')
            if hasattr(item, 'igst_amount'):
                delattr(item, 'igst_amount')
            if hasattr(item, 'cess_amount'):
                delattr(item, 'cess_amount')

            # If item has a discount, reverse-calculate the original price_list_rate
            if discount_pct > 0 and discount_pct < 100:
                if item_rate > 0:
                    # Reverse calculation to get original price
                    item.price_list_rate = item_rate / (1 - discount_pct / 100)
                elif not item.get("price_list_rate"):
                    # Fallback: if rate is 0 but discount exists (edge case)
                    item.price_list_rate = item_rate
            elif not item.get("price_list_rate"):
                # No discount or price_list_rate not set - use rate as is
                item.price_list_rate = item_rate

            # Ensure price_list_rate is never less than rate (data integrity)
            if flt(item.price_list_rate) < item_rate:
                item.price_list_rate = item_rate

            # IMPORTANT: Keep the rate from frontend (do NOT set to 0)
            # ERPNext will recalculate if needed, but preserving frontend rate
            # prevents rounding issues and ensures UI matches invoice
            
            # Ensure item amount is set (needed for tax calculation)
            if not item.amount:
                item.amount = flt(item_rate) * flt(item.qty or 1)

        # Set invoice flags BEFORE calculations
        invoice_doc.is_pos = 1
        invoice_doc.update_stock = 1

        # ========================================================================
        # ROUNDING CONFIGURATION
        # ========================================================================
        # Load rounding preference from POS Settings
        # When disabled (0): ERPNext rounds to nearest whole number
        # When enabled (1): Shows exact amount without rounding
        # ========================================================================
        disable_rounded = 1  # Default: disable rounding for POS (show exact amounts)

        if pos_profile:
            try:
                pos_settings_value = frappe.db.get_value(
                    "POS Settings",
                    {"pos_profile": pos_profile},
                    "disable_rounded_total"
                )
                if pos_settings_value is not None:
                    disable_rounded = cint(pos_settings_value)
            except Exception as e:
                # Log error but continue with default
                frappe.log_error(f"Error loading rounding setting: {str(e)}", "POS Invoice Creation")

        invoice_doc.disable_rounded_total = disable_rounded

        # Handle tax inclusive mode from POS
        tax_inclusive = cint(data.get("custom_is_this_tax_included_in_basic_rate", 0))
        if tax_inclusive:
            invoice_doc.custom_is_this_tax_included_in_basic_rate = 1

        # Determine correct tax template based on customer's GST state
        # This handles CGST+SGST (intra-state) vs IGST (inter-state)
        # Uses comprehensive GST tax utilities that consider customer address and branch
        tax_template = data.get("taxes_and_charges")
        shipping_address = data.get("shipping_address_name") or invoice_doc.get("shipping_address_name")
        
        if tax_template:
            invoice_doc.taxes_and_charges = tax_template
        elif invoice_doc.customer and invoice_doc.company:
            # Auto-detect tax template using comprehensive GST utilities
            try:
                from pos_next.api.gst_tax import get_gst_tax_template
                # Pass branch if available for better non-GST customer handling
                detected_template = get_gst_tax_template(
                    invoice_doc.company,
                    customer=invoice_doc.customer,
                    shipping_address=shipping_address,
                    branch=invoice_doc.get("branch")
                )
                if detected_template:
                    invoice_doc.taxes_and_charges = detected_template
            except Exception as e:
                # If GST tax lookup fails, log but don't break invoice creation
                frappe.log_error(
                    f"Error detecting GST tax template: {str(e)}",
                    "GST Tax Template Detection Error"
                )

        # CRITICAL: Preserve taxes_and_charges from frontend BEFORE set_missing_values()
        # set_pos_fields() might overwrite it if not selected in POS Profile
        taxes_and_charges_from_frontend = invoice_doc.taxes_and_charges

        # Preserve remarks before set_missing_values (in case it gets overwritten)
        remarks_from_frontend = data.get("remarks") or invoice_doc.get("remarks")

        # Populate missing fields (company, currency, accounts, etc.)
        original_set_pos_fields = invoice_doc.set_pos_fields

        def set_pos_fields_preserving_manual_pricing(for_validate=False):
            pos = original_set_pos_fields(for_validate)
            invoice_doc.ignore_pricing_rule = 1
            invoice_doc.flags.ignore_pricing_rule = True
            return pos

        invoice_doc.set_pos_fields = set_pos_fields_preserving_manual_pricing
        try:
            invoice_doc.set_missing_values()
        finally:
            invoice_doc.set_pos_fields = original_set_pos_fields

        # If set_pos_fields() cleared taxes_and_charges but we had one from frontend, restore it
        if not invoice_doc.taxes_and_charges and taxes_and_charges_from_frontend:
            invoice_doc.taxes_and_charges = taxes_and_charges_from_frontend

        # Restore remarks from frontend if provided (after set_missing_values)
        if remarks_from_frontend:
            invoice_doc.remarks = remarks_from_frontend
        
        # Ensure discount_amount is set if provided (before tax calculation)
        discount_amount = flt(data.get("discount_amount") or 0)
        if discount_amount:
            invoice_doc.discount_amount = discount_amount
            invoice_doc.apply_discount_on = "Net Total"
        
        # Use utility functions for tax handling
        from pos_next.api.tax_utils import (
            filter_rcm_taxes, 
            apply_tax_inclusive_settings, 
            ensure_taxes_loaded,
            calculate_taxes_if_needed
        )
        
        # Ensure taxes are loaded if template is set
        if not invoice_doc.get("taxes") and invoice_doc.taxes_and_charges:
            ensure_taxes_loaded(invoice_doc)
        
        # Filter RCM taxes
        filter_rcm_taxes(invoice_doc)
        
        # Final check - if still no taxes, log warning
        if not invoice_doc.get("taxes") and invoice_doc.taxes_and_charges:
            frappe.log_error(
                f"WARNING: taxes_and_charges is set ({invoice_doc.taxes_and_charges}) but no taxes were loaded!",
                "POS Tax Warning"
            )

        # Apply tax-inclusive settings and calculate taxes if needed
        if tax_inclusive:
            apply_tax_inclusive_settings(invoice_doc, tax_inclusive=tax_inclusive)
            calculate_taxes_if_needed(invoice_doc, force=True)
        
        # IMPORTANT: Recalculate taxes and totals after setting discount_amount
        # This ensures grand_total is updated correctly before validation
        # Note: We don't call calculate_paid_amount() here because payments might not be set up yet during draft creation
        # Also ensure taxes are recalculated to avoid GST validation errors from India Compliance
        if discount_amount:
            try:
                invoice_doc.run_method("calculate_taxes_and_totals")
            except Exception as calc_error:
                frappe.log_error(
                    title="POS Invoice Discount Calculation Error",
                    message=f"Invoice: {invoice_doc.name if hasattr(invoice_doc, 'name') else 'NEW'}, Discount: {discount_amount}, Error: {str(calc_error)}\n{frappe.get_traceback()}"
                )
                # Don't fail - let ERPNext handle it during save
        
        # Always recalculate taxes before save to ensure GST amounts are correct for India Compliance validation
        # This is critical because India Compliance validates GST amounts in before_save hook
        try:
            if invoice_doc.get("taxes") and len(invoice_doc.get("taxes", [])) > 0:
                invoice_doc.run_method("calculate_taxes_and_totals")
        except Exception as tax_calc_error:
            # Log but don't fail - let ERPNext handle it
            frappe.log_error(
                title="POS Invoice Tax Recalculation Error",
                message=f"Invoice: {invoice_doc.name if hasattr(invoice_doc, 'name') else 'NEW'}, Error: {str(tax_calc_error)}\n{frappe.get_traceback()}"
            )
            
            # Verify taxes were calculated - log warning if still zero
            if invoice_doc.get("taxes"):
                total_tax = sum(flt(tax.tax_amount or 0) for tax in invoice_doc.get("taxes", []))
                if total_tax == 0:
                    frappe.log_error(
                        f"WARNING: Tax-inclusive mode enabled but tax amount is 0. "
                        f"Invoice: {invoice_doc.name if hasattr(invoice_doc, 'name') else 'NEW'}",
                        "POS Tax Calculation Warning"
                    )

        # Set accounts for payment methods before saving
        for payment in invoice_doc.payments:
            if payment.mode_of_payment and not payment.get("account"):
                try:
                    account_info = get_payment_account(
                        payment.mode_of_payment, invoice_doc.company
                    )
                    payment.account = account_info["account"]
                except Exception:
                    pass  # Will be handled during save

        # For return invoices, ensure payments are negative
        if invoice_doc.is_return:
            for payment in invoice_doc.payments:
                payment.amount = -abs(payment.amount)
                if payment.base_amount:
                    payment.base_amount = -abs(payment.base_amount)

            invoice_doc.paid_amount = flt(sum(p.amount for p in invoice_doc.payments))
            invoice_doc.base_paid_amount = flt(
                sum(p.base_amount or 0 for p in invoice_doc.payments)
            )

        # Validate and track POS Coupon if coupon_code is provided
        coupon_code = data.get("coupon_code")
        if coupon_code:
            # Validate POS Coupon exists and is valid
            if frappe.db.table_exists("POS Coupon"):
                from pos_next.pos_next.doctype.pos_coupon.pos_coupon import check_coupon_code

                coupon_result = check_coupon_code(
                    coupon_code,
                    customer=invoice_doc.customer,
                    company=invoice_doc.company
                )

                if not coupon_result.get("valid"):
                    frappe.throw(_(coupon_result.get("msg", "Invalid coupon code")))

                # Sales Invoice.coupon_code links to ERPNext "Coupon Code";
                # only set it when such a record exists (POS-only coupons would
                # fail link validation). ERPNext then tracks usage itself.
                from pos_next.api.erpnext_coupons import resolve_invoice_coupon_link
                invoice_doc.coupon_code = resolve_invoice_coupon_link(coupon_code)

        # Handle custom_finance_lender_payments if provided
        finance_lender_payments = data.get("custom_finance_lender_payments")
        if finance_lender_payments:
            # Clear existing finance lender payments
            invoice_doc.set("custom_finance_lender_payments", [])
            
            # Add new finance lender payments
            for payment in finance_lender_payments:
                invoice_doc.append("custom_finance_lender_payments", {
                    "mode": payment.get("mode"),
                    "finance_lender": payment.get("finance_lender"),
                    "amount": flt(payment.get("amount", 0)),
                    "reference_no": payment.get("reference_no", ""),
                })

        # Set place_of_supply BEFORE save so India Compliance's before_validate
        # hook sees it already set and does not override it with the company state.
        if invoice_doc.customer and invoice_doc.company:
            try:
                from pos_next.api.gst_tax import get_place_of_supply as _get_pos
                _pos = _get_pos(
                    invoice_doc.customer,
                    invoice_doc.company,
                    shipping_address=invoice_doc.get("shipping_address_name"),
                    branch=invoice_doc.get("branch"),
                )
                if _pos:
                    invoice_doc.place_of_supply = _pos
            except Exception:
                pass

        # Save as draft — but only if not already submitted
        invoice_doc.flags.ignore_permissions = True
        frappe.flags.ignore_account_permission = True
        db_docstatus = frappe.db.get_value(doctype, invoice_doc.name, "docstatus") if invoice_doc.name else None
        if db_docstatus == 1:
            # Invoice already submitted; return it without attempting a draft save
            return invoice_doc.as_dict()
        invoice_doc.docstatus = 0
        invoice_doc.save()

        return invoice_doc.as_dict()
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Update Invoice Error")
        raise


@frappe.whitelist()
def submit_invoice(data, invoice=None):
    """Build and submit a POS Sales Invoice atomically in a single server call.

    The naming series number is only allocated at insert(), so if any
    validation fails before that point no gap is created in the series.
    If insert() succeeds but submit() fails, the inserted draft is deleted
    (a gap occurs, but this is unavoidable and rare).

    ``update_invoice`` is no longer called — all invoice-building logic
    runs here so there is no intermediate draft saved between the two steps.

    Backward-compatible: old frontend sent invoice=<full doc>&data=<{change_amount,advances}>.
    New frontend sends data=<full invoice JSON> only.
    """
    try:
        data = json.loads(data) if isinstance(data, str) else data

        # ── Backward compatibility: old two-param calling convention ──────────
        # Old frontend: invoice=<full doc JSON>, data=<{change_amount, advances, ...}>
        # New frontend: data=<full invoice JSON with all fields>
        if invoice is not None:
            invoice_parsed = json.loads(invoice) if isinstance(invoice, str) else invoice
            extra_fields = {k: v for k, v in (data or {}).items()
                            if k in ("change_amount", "advances", "customer_credit_dict",
                                     "redeemed_customer_credit", "coupon_code",
                                     "custom_finance_lender_payments", "sales_team")}
            data = {**invoice_parsed, **extra_fields}
            # Old frontend already created a draft via update_invoice before calling here.
            # Delete it and reclaim its name so the atomic insert() below reuses the same
            # invoice number — no gap in the naming series.
            _old_draft_name = invoice_parsed.get("name")
            if _old_draft_name and frappe.db.exists("Sales Invoice", _old_draft_name):
                if frappe.db.get_value("Sales Invoice", _old_draft_name, "docstatus") == 0:
                    frappe.delete_doc(
                        "Sales Invoice", _old_draft_name, force=True, ignore_permissions=True
                    )
                    data["_reclaim_name"] = _old_draft_name

        pos_profile = data.get("pos_profile")
        doctype = "Sales Invoice"

        # ── Extract submission-specific fields ─────────────────────────────
        reclaim_name = data.pop("_reclaim_name", None)  # set by backward-compat block above
        idempotency_key = data.pop("idempotency_key", None) or None
        advances_data = data.get("advances") or []
        sales_team_data = data.get("sales_team") or []
        finance_lender_data = data.get("custom_finance_lender_payments") or []
        customer_credit_dict = data.get("customer_credit_dict")
        redeemed_customer_credit = data.get("redeemed_customer_credit")
        coupon_code = data.get("coupon_code")
        tax_inclusive = cint(data.get("custom_is_this_tax_included_in_basic_rate", 0))
        shipping_address = data.get("shipping_address_name")
        discount_amount = flt(data.get("discount_amount") or 0)
        custom_discount_ledger = data.get("custom_discount_ledger") or []

        # ── Idempotency guard: return already-submitted invoice for this key ──
        # Handles network-retry scenario: if the first request succeeded but the
        # response never reached the client, a retry with the same key returns the
        # existing invoice instead of inserting a duplicate (and wasting a number).
        if idempotency_key:
            existing_name = frappe.db.get_value(
                "Sales Invoice",
                {"custom_idempotency_key": idempotency_key, "docstatus": 1},
                "name",
            )
            if existing_name:
                frappe.logger().info(
                    f"[POS Submit] Idempotent replay for key={idempotency_key}: returning {existing_name}"
                )
                existing = frappe.get_doc("Sales Invoice", existing_name)
                return {
                    "name": existing.name,
                    "status": existing.docstatus,
                    "grand_total": existing.grand_total,
                    "total": existing.total,
                    "net_total": existing.net_total,
                    "outstanding_amount": existing.outstanding_amount,
                    "paid_amount": existing.paid_amount,
                    "change_amount": getattr(existing, "change_amount", 0),
                }

        # Preserve remarks before any ORM processing
        remarks = data.get("remarks")
        if remarks:
            remarks = remarks.strip() if isinstance(remarks, str) else None
        remarks = remarks or None

        # ── Build invoice doc in memory — no DB write yet ──────────────────
        # Strip "name" so Frappe always creates a fresh document.
        # The naming-series counter is NOT touched until insert().
        invoice_data = {k: v for k, v in data.items() if k != "name"}
        invoice_data["doctype"] = doctype
        # Keep cart rule names out of ERPNext's pricing engine: with
        # ignore_pricing_rule=1 it removes item discounts when rules are present.
        applied_item_rules = []
        invoice_data["items"] = [dict(item) for item in invoice_data.get("items", [])]
        for item in invoice_data["items"]:
            legacy_rules = item.pop("pricing_rules", None)
            applied_item_rules.append(item.pop("pos_applied_pricing_rules", None) or legacy_rules or [])
        invoice_doc = frappe.get_doc(invoice_data)
        invoice_doc.flags.pos_applied_item_rules = applied_item_rules

        # ── POS Profile: company, currency, branch ─────────────────────────
        pos_profile_doc = None
        if pos_profile:
            try:
                pos_profile_doc = frappe.get_cached_doc("POS Profile", pos_profile)
            except Exception:
                frappe.throw(_("Unable to load POS Profile {0}").format(pos_profile))

            invoice_doc.pos_profile = pos_profile
            if pos_profile_doc.company and not invoice_doc.get("company"):
                invoice_doc.company = pos_profile_doc.company
            if pos_profile_doc.currency and not invoice_doc.get("currency"):
                invoice_doc.currency = pos_profile_doc.currency
            if hasattr(pos_profile_doc, "branch") and pos_profile_doc.branch:
                invoice_doc.branch = pos_profile_doc.branch
                for item in invoice_doc.get("items", []):
                    item.branch = pos_profile_doc.branch

        company = invoice_doc.get("company") or (
            pos_profile_doc.company if pos_profile_doc else None
        )

        # ── Return-invoice validation ───────────────────────────────────────
        if invoice_doc.is_return and invoice_doc.get("return_against"):
            validation = validate_return_items(
                invoice_doc.return_against,
                [d.as_dict() for d in invoice_doc.items],
                doctype=doctype,
            )
            if not validation.get("valid"):
                frappe.throw(validation.get("message"))

        # ── Customer creation ───────────────────────────────────────────────
        customer_name = invoice_doc.get("customer")
        if customer_name and not frappe.db.exists("Customer", customer_name):
            try:
                cust = frappe.get_doc({
                    "doctype": "Customer",
                    "customer_name": customer_name,
                    "customer_group": "All Customer Groups",
                    "territory": "All Territories",
                    "customer_type": "Individual",
                })
                cust.flags.ignore_permissions = True
                cust.insert()
                invoice_doc.customer = cust.name
                invoice_doc.customer_name = cust.customer_name
            except Exception as e:
                frappe.log_error(f"Failed to create customer {customer_name}: {e}")

        # ── Pricing rules ───────────────────────────────────────────────────
        invoice_doc.ignore_pricing_rule = 1
        invoice_doc.flags.ignore_pricing_rule = True

        # ── Discount / price_list_rate reverse-calculation ──────────────────
        for item in invoice_doc.get("items", []):
            item_rate = flt(item.rate or 0)
            discount_pct = flt(item.discount_percentage or 0)

            for attr in ("tax_amount", "cgst_amount", "sgst_amount", "igst_amount", "cess_amount"):
                if hasattr(item, attr):
                    delattr(item, attr)

            if discount_pct > 0 and discount_pct < 100:
                if item_rate > 0 and not flt(item.get("price_list_rate")):
                    # Only reverse-calculate if the frontend didn't send price_list_rate.
                    # Reverse-calc introduces floating-point drift (e.g. 9000.09 instead of
                    # 9000) that makes ERPNext's calculate_item_rate fall through on submit
                    # and quietly drop the discount, producing grand_total = MRP instead of
                    # the discounted price and leaving the invoice partially paid.
                    item.price_list_rate = item_rate / (1 - discount_pct / 100)
                elif not flt(item.get("price_list_rate")):
                    item.price_list_rate = item_rate
            elif not flt(item.get("price_list_rate")):
                item.price_list_rate = item_rate

            if flt(item.price_list_rate) < item_rate:
                item.price_list_rate = item_rate

            if not item.amount:
                item.amount = flt(item_rate) * flt(item.qty or 1)

        # ── Invoice flags ───────────────────────────────────────────────────
        invoice_doc.is_pos = 1
        invoice_doc.update_stock = 1

        # ── Rounding ────────────────────────────────────────────────────────
        disable_rounded = 1
        if pos_profile:
            try:
                val = frappe.db.get_value(
                    "POS Settings", {"pos_profile": pos_profile}, "disable_rounded_total"
                )
                if val is not None:
                    disable_rounded = cint(val)
            except Exception as e:
                frappe.log_error(f"Error loading rounding setting: {str(e)}", "POS Invoice Creation")
        invoice_doc.disable_rounded_total = disable_rounded

        # ── Tax-inclusive flag ──────────────────────────────────────────────
        invoice_doc.custom_is_this_tax_included_in_basic_rate = 1 if tax_inclusive else 0

        # ── GST tax template ────────────────────────────────────────────────
        tax_template = data.get("taxes_and_charges")
        if tax_template:
            invoice_doc.taxes_and_charges = tax_template
        elif invoice_doc.customer and invoice_doc.company:
            try:
                from pos_next.api.gst_tax import get_gst_tax_template
                detected = get_gst_tax_template(
                    invoice_doc.company,
                    customer=invoice_doc.customer,
                    shipping_address=shipping_address,
                    branch=invoice_doc.get("branch"),
                )
                if detected:
                    invoice_doc.taxes_and_charges = detected
            except Exception as e:
                frappe.log_error(
                    f"Error detecting GST tax template: {str(e)}",
                    "GST Tax Template Detection Error",
                )

        taxes_and_charges_preserved = invoice_doc.taxes_and_charges

        # ── set_missing_values ──────────────────────────────────────────────
        # Save payments before set_missing_values() — update_multi_mode_option()
        # (called internally) clears all payment rows and replaces them with
        # POS profile defaults at amount=0. on_submit then removes those zero-
        # amount rows via clear_unallocated_mode_of_payments(), leaving the
        # invoice with no payments and an outstanding balance equal to the total.
        original_payments = [
            {
                "mode_of_payment": p.mode_of_payment,
                "amount": flt(p.amount),
                "type": p.type,
                "account": p.account,
            }
            for p in invoice_doc.payments
            if flt(p.amount)
        ]

        original_set_pos_fields = invoice_doc.set_pos_fields

        def set_pos_fields_preserving_manual_pricing(for_validate=False):
            pos = original_set_pos_fields(for_validate)
            invoice_doc.ignore_pricing_rule = 1
            invoice_doc.flags.ignore_pricing_rule = True
            return pos

        invoice_doc.set_pos_fields = set_pos_fields_preserving_manual_pricing
        try:
            invoice_doc.set_missing_values()
        finally:
            invoice_doc.set_pos_fields = original_set_pos_fields

        # Restore original payments if set_missing_values wiped them
        if original_payments:
            invoice_doc.set("payments", [])
            for p in original_payments:
                invoice_doc.append("payments", p)

        if not invoice_doc.taxes_and_charges and taxes_and_charges_preserved:
            invoice_doc.taxes_and_charges = taxes_and_charges_preserved

        if remarks:
            invoice_doc.remarks = remarks

        # ── Discount amount + ledger ────────────────────────────────────────
        if discount_amount:
            invoice_doc.discount_amount = discount_amount
            invoice_doc.apply_discount_on = "Net Total"
            if custom_discount_ledger:
                invoice_doc.set("custom_discount_ledger", [])
                for row in custom_discount_ledger:
                    invoice_doc.append("custom_discount_ledger", {
                        "discount_ledger": row.get("discount_ledger"),
                        "actual_discount": flt(row.get("actual_discount", 0)),
                        "discount": flt(row.get("discount", 0)),
                    })

        # ── Tax utilities ───────────────────────────────────────────────────
        from pos_next.api.tax_utils import (
            filter_rcm_taxes,
            apply_tax_inclusive_settings,
            ensure_taxes_loaded,
            calculate_taxes_if_needed,
        )

        if not invoice_doc.get("taxes") and invoice_doc.taxes_and_charges:
            ensure_taxes_loaded(invoice_doc)

        filter_rcm_taxes(invoice_doc)

        if tax_inclusive:
            apply_tax_inclusive_settings(invoice_doc, tax_inclusive=tax_inclusive)
            calculate_taxes_if_needed(invoice_doc, force=True)

        try:
            if invoice_doc.get("taxes"):
                invoice_doc.run_method("calculate_taxes_and_totals")
        except Exception as tax_calc_error:
            frappe.log_error(
                title="POS Invoice Tax Recalculation Error",
                message=f"Invoice: NEW, Error: {str(tax_calc_error)}\n{frappe.get_traceback()}",
            )

        if discount_amount:
            try:
                invoice_doc.run_method("calculate_taxes_and_totals")
            except Exception:
                pass

        # ── Payment accounts ────────────────────────────────────────────────
        for payment in invoice_doc.payments:
            if payment.mode_of_payment and not payment.get("account"):
                try:
                    account_info = get_payment_account(payment.mode_of_payment, invoice_doc.company)
                    payment.account = account_info["account"]
                except Exception:
                    pass

        # For return invoices ensure payments are negative
        if invoice_doc.is_return:
            for payment in invoice_doc.payments:
                payment.amount = -abs(payment.amount)
                if payment.base_amount:
                    payment.base_amount = -abs(payment.base_amount)
            invoice_doc.paid_amount = flt(sum(p.amount for p in invoice_doc.payments))
            invoice_doc.base_paid_amount = flt(
                sum(p.base_amount or 0 for p in invoice_doc.payments)
            )

        # ── Coupon validation (before insert so invalid coupon aborts early) ─
        if coupon_code and frappe.db.table_exists("POS Coupon"):
            from pos_next.pos_next.doctype.pos_coupon.pos_coupon import check_coupon_code
            coupon_result = check_coupon_code(
                coupon_code, customer=invoice_doc.customer, company=invoice_doc.company
            )
            if not coupon_result.get("valid"):
                frappe.throw(_(coupon_result.get("msg", "Invalid coupon code")))
            from pos_next.api.erpnext_coupons import resolve_invoice_coupon_link
            invoice_doc.coupon_code = resolve_invoice_coupon_link(coupon_code)

        # ── Finance lender payments ─────────────────────────────────────────
        if finance_lender_data:
            invoice_doc.set("custom_finance_lender_payments", [])
            for fp in finance_lender_data:
                invoice_doc.append("custom_finance_lender_payments", {
                    "mode": fp.get("mode"),
                    "finance_lender": fp.get("finance_lender"),
                    "amount": flt(fp.get("amount", 0)),
                    "reference_no": fp.get("reference_no", ""),
                })

        # ── Place of supply ─────────────────────────────────────────────────
        if invoice_doc.customer and invoice_doc.company:
            try:
                from pos_next.api.gst_tax import get_place_of_supply as _get_pos
                _pos = _get_pos(
                    invoice_doc.customer,
                    invoice_doc.company,
                    shipping_address=invoice_doc.get("shipping_address_name"),
                    branch=invoice_doc.get("branch"),
                )
                if _pos:
                    invoice_doc.place_of_supply = _pos
            except Exception:
                pass

        # ── Sales team ──────────────────────────────────────────────────────
        if sales_team_data:
            invoice_doc.set("sales_team", [])
            for member in sales_team_data:
                invoice_doc.append("sales_team", {
                    "sales_person": member.get("sales_person"),
                    "allocated_percentage": member.get("allocated_percentage", 0),
                })

        # ── Advances ────────────────────────────────────────────────────────
        filtered_advances = [
            adv for adv in advances_data if flt(adv.get("allocated_amount", 0)) > 0
        ]
        frappe.logger().info(f"[POS Advances] advances to set: {filtered_advances}")
        if filtered_advances:
            invoice_doc.set("advances", [])
            for adv in filtered_advances:
                invoice_doc.append("advances", {
                    "reference_type": adv.get("reference_type"),
                    "reference_name": adv.get("reference_name"),
                    "reference_row": adv.get("reference_row") or "",
                    "remarks": adv.get("remarks") or "",
                    "advance_amount": flt(adv.get("advance_amount", 0)),
                    "allocated_amount": flt(adv.get("allocated_amount", 0)),
                    "ref_exchange_rate": flt(adv.get("ref_exchange_rate") or 1),
                })

        # ── Auto-set return batches ─────────────────────────────────────────
        _auto_set_return_batches(invoice_doc)

        if remarks:
            invoice_doc.remarks = remarks

        # ── INSERT — naming series allocated here ───────────────────────────
        # Nothing has been written to the DB up to this point.
        # If any pre-insert validation above threw, no series number was used.
        # reclaim_name: backward-compat path deleted the old draft and wants to reuse
        # its name so there is no gap in the invoice numbering series.
        if reclaim_name:
            invoice_doc.name = reclaim_name
        invoice_doc.flags.ignore_permissions = True
        frappe.flags.ignore_account_permission = True
        invoice_doc.flags.populate_pos_pricing_rules = True
        invoice_doc.insert()

        frappe.logger().info(f"[POS Submit] Inserted: {invoice_doc.name}")

        # Re-check advances after insert (validate hooks may have cleared them)
        if filtered_advances:
            allocated_in_doc = sum(flt(a.allocated_amount) for a in invoice_doc.get("advances", []))
            allocated_in_data = sum(flt(a.get("allocated_amount", 0)) for a in filtered_advances)
            if allocated_in_doc < allocated_in_data:
                frappe.logger().warning(
                    f"[POS Advances] Advances lost after insert! Resetting. "
                    f"Doc had {allocated_in_doc}, data has {allocated_in_data}"
                )
                invoice_doc.set("advances", [])
                for adv in filtered_advances:
                    invoice_doc.append("advances", {
                        "reference_type": adv.get("reference_type"),
                        "reference_name": adv.get("reference_name"),
                        "reference_row": adv.get("reference_row") or "",
                        "remarks": adv.get("remarks") or "",
                        "advance_amount": flt(adv.get("advance_amount", 0)),
                        "allocated_amount": flt(adv.get("allocated_amount", 0)),
                        "ref_exchange_rate": flt(adv.get("ref_exchange_rate") or 1),
                    })

        if remarks:
            invoice_doc.remarks = remarks

        # ── SUBMIT ──────────────────────────────────────────────────────────
        # If this fails we delete the inserted draft.
        # A gap in the naming series is created here — this is unavoidable
        # but rare (only on genuine validation/stock errors at submit time).
        try:
            invoice_doc.submit()
        except Exception as submit_error:
            _invoice_name = invoice_doc.name
            _error_msg = f"Invoice: {_invoice_name}, Error: {str(submit_error)}\n{frappe.get_traceback()}"
            frappe.errprint(f"POS Invoice Submit Failed: {str(submit_error)}")

            # Rollback BEFORE any cancel attempt. submit() leaves the DB in a partially
            # committed state (docstatus=1 written by db_update, possibly partial SLEs).
            # If we call cancel() on that state, ERPNext creates reversal SLEs that
            # incorrectly reset serial number status back to Active — even though the
            # original valid invoice already set them to Delivered.
            frappe.db.rollback()

            try:
                frappe.log_error(
                    title="POS Invoice Submit Error",
                    message=_error_msg,
                    reference_doctype="Sales Invoice",
                    reference_name=_invoice_name,
                )
                # After rollback the invoice is back to draft (docstatus=0) or gone.
                # Delete it directly — no cancel needed, no reversal SLEs created.
                if frappe.db.exists("Sales Invoice", _invoice_name):
                    frappe.delete_doc(
                        "Sales Invoice", _invoice_name, force=True, ignore_permissions=True
                    )
                frappe.db.commit()
            except Exception:
                pass
            raise submit_error

        # ── Post-submit: reconcile finance lender Journal Entries ──────────
        # All on_submit hooks (including the lender JE creator) have completed now,
        # so derive outstanding/status from ERPNext's Payment Ledger. The on_submit
        # hook also queues this after commit for submission paths outside this API.
        if finance_lender_data:
            try:
                from pos_next.api.sales_invoice_hooks import reconcile_finance_lender_outstanding
                reconcile_finance_lender_outstanding(invoice_doc.name)
                invoice_doc.reload()
            except Exception as fl_err:
                frappe.log_error(
                    title="Finance Lender Outstanding Reconciliation Error",
                    message=f"Invoice: {invoice_doc.name}, Error: {str(fl_err)}\n{frappe.get_traceback()}",
                )

        # ── Post-submit: coupon usage increment ────────────────────────────
        if coupon_code and frappe.db.table_exists("POS Coupon"):
            try:
                from pos_next.pos_next.doctype.pos_coupon.pos_coupon import increment_coupon_usage
                increment_coupon_usage(coupon_code)
            except Exception as e:
                frappe.log_error(
                    title="Failed to increment coupon usage",
                    message=f"Coupon: {coupon_code}, Error: {str(e)}",
                )

        # ── Post-submit: advance reconciliation ────────────────────────────
        if filtered_advances:
            try:
                submitted = frappe.get_doc("Sales Invoice", invoice_doc.name)
                frappe.logger().info(
                    f"[POS Advances] After submit, advances on doc: {len(submitted.get('advances', []))}"
                )
                if submitted.get("advances"):
                    submitted.flags.ignore_permissions = True
                    frappe.flags.ignore_account_permission = True
                    submitted.update_against_document_in_jv()
                    frappe.logger().info("[POS Advances] update_against_document_in_jv completed")
                else:
                    frappe.logger().warning("[POS Advances] No advances on submitted invoice, skipping reconciliation")
            except Exception as adv_error:
                frappe.log_error(
                    title="POS Advance Reconciliation Error",
                    message=f"Invoice: {invoice_doc.name}, Error: {str(adv_error)}\n{frappe.get_traceback()}",
                    reference_doctype="Sales Invoice",
                    reference_name=invoice_doc.name,
                )

        # ── Post-submit: force-write remarks ───────────────────────────────
        if remarks:
            frappe.db.set_value(
                "Sales Invoice", invoice_doc.name, "remarks", remarks, update_modified=False
            )
            frappe.db.commit()

        # ── Post-submit: store idempotency key for replay protection ────────
        if idempotency_key:
            try:
                frappe.db.set_value(
                    "Sales Invoice",
                    invoice_doc.name,
                    "custom_idempotency_key",
                    idempotency_key,
                    update_modified=False,
                )
                frappe.db.commit()
            except Exception:
                # Non-fatal: field may not exist yet (before first migrate after install)
                pass

        # ── Post-submit: credit redemption ──────────────────────────────────
        if redeemed_customer_credit and customer_credit_dict:
            try:
                from pos_next.api.credit_sales import redeem_customer_credit
                redeem_customer_credit(invoice_doc.name, customer_credit_dict)
            except Exception as credit_error:
                frappe.log_error(
                    title="Credit Redemption Error",
                    message=f"Invoice: {invoice_doc.name}, Error: {str(credit_error)}\n{frappe.get_traceback()}",
                )
                frappe.msgprint(
                    _(
                        "Invoice submitted successfully but credit redemption failed. "
                        "Please contact administrator."
                    ),
                    alert=True,
                    indicator="orange",
                )

        return {
            "name": invoice_doc.name,
            "status": invoice_doc.docstatus,
            "grand_total": invoice_doc.grand_total,
            "total": invoice_doc.total,
            "net_total": invoice_doc.net_total,
            "outstanding_amount": invoice_doc.outstanding_amount,
            "paid_amount": invoice_doc.paid_amount,
            "change_amount": getattr(invoice_doc, "change_amount", 0),
        }
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Submit Invoice Error")
        raise


# ==========================================
# Invoice History Management
# ==========================================


@frappe.whitelist()
def get_invoice(invoice_name):
	"""
	Get a single invoice with all details for POS.

	Args:
		invoice_name: Sales Invoice name

	Returns:
		Complete invoice document with items and payments
	"""
	if not invoice_name:
		frappe.throw(_("Invoice name is required"))

	if not frappe.db.exists("Sales Invoice", invoice_name):
		frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

	# Check permissions
	if not frappe.has_permission("Sales Invoice", "read", invoice_name):
		frappe.throw(_("You don't have permission to view this invoice"))

	# Get invoice document
	invoice = frappe.get_doc("Sales Invoice", invoice_name)

	return invoice.as_dict()


@frappe.whitelist()
def get_invoices(pos_profile, limit=100):
	"""
	Get list of invoices for a POS Profile.

	Args:
		pos_profile: POS Profile name
		limit: Maximum number of invoices to return (default 100)

	Returns:
		List of invoices with details
	"""
	if not pos_profile:
		frappe.throw(_("POS Profile is required"))

	# Check if user has access to this POS Profile
	has_access = frappe.db.exists(
		"POS Profile User",
		{"parent": pos_profile, "user": frappe.session.user}
	)

	if not has_access and not frappe.has_permission("Sales Invoice", "read"):
		frappe.throw(_("You don't have access to this POS Profile"))

	# Query for invoices
	invoices = frappe.db.sql("""
		SELECT
			name,
			customer,
			customer_name,
			posting_date,
			posting_time,
			grand_total,
			paid_amount,
			outstanding_amount,
			status,
			docstatus,
			is_return,
			return_against
		FROM
			`tabSales Invoice`
		WHERE
			pos_profile = %(pos_profile)s
			AND docstatus = 1
			AND is_pos = 1
		ORDER BY
			posting_date DESC,
			posting_time DESC
		LIMIT %(limit)s
	""", {
		"pos_profile": pos_profile,
		"limit": limit
	}, as_dict=True)

	# Load items for each invoice for filtering purposes
	for invoice in invoices:
		items = frappe.db.sql("""
			SELECT
				item_code,
				item_name,
				qty,
				rate,
				amount
			FROM
				`tabSales Invoice Item`
			WHERE
				parent = %(invoice_name)s
			ORDER BY
				idx
		""", {
			"invoice_name": invoice.name
		}, as_dict=True)
		invoice.items = items

	return invoices


# ==========================================
# Draft Invoice Management
# ==========================================


@frappe.whitelist()
def get_draft_invoices(pos_opening_shift, doctype="Sales Invoice"):
    """Get all draft invoices for a POS opening shift."""
    filters = {
        "docstatus": 0,
    }

    # Add pos_opening_shift filter if the field exists
    if frappe.db.has_column(doctype, "pos_opening_shift"):
        filters["pos_opening_shift"] = pos_opening_shift

    # Performance: Get all invoice names first
    invoices_list = frappe.get_list(
        doctype,
        filters=filters,
        fields=["name"],
        limit_page_length=0,
        order_by="modified desc",
    )

    # Performance: Batch load all documents at once using get_cached_doc
    # This leverages Frappe's internal caching and is faster than individual queries
    data = []
    for invoice in invoices_list:
        data.append(frappe.get_cached_doc(doctype, invoice["name"]))

    return data


@frappe.whitelist()
def delete_invoice(invoice):
    """Delete draft invoice."""
    doctype = "Sales Invoice"

    if not frappe.db.exists(doctype, invoice):
        frappe.throw(_("Invoice {0} does not exist").format(invoice))

    # Check if it's a draft
    if frappe.db.get_value(doctype, invoice, "docstatus") != 0:
        frappe.throw(_("Cannot delete submitted invoice {0}").format(invoice))

    frappe.delete_doc(doctype, invoice, force=1)
    return _("Invoice {0} Deleted").format(invoice)


@frappe.whitelist()
def cleanup_old_drafts(pos_profile=None, max_age_hours=24):
    """
    Clean up old draft invoices to prevent stock reservation issues.
    Deletes drafts older than max_age_hours (default 24 hours).
    """
    from datetime import datetime, timedelta

    doctype = "Sales Invoice"
    cutoff_time = datetime.now() - timedelta(hours=int(max_age_hours))

    filters = {
        "docstatus": 0,  # Draft only
        "modified": ["<", cutoff_time.strftime("%Y-%m-%d %H:%M:%S")],
    }

    # Optionally filter by POS profile
    if pos_profile:
        filters["pos_profile"] = pos_profile

    # Get old drafts
    old_drafts = frappe.get_all(
        doctype,
        filters=filters,
        fields=["name", "modified"],
        limit_page_length=100,  # Safety limit
    )

    deleted_count = 0
    for draft in old_drafts:
        try:
            frappe.delete_doc(
                doctype, draft["name"], force=True, ignore_permissions=True
            )
            deleted_count += 1
        except Exception as e:
            frappe.log_error(
                f"Failed to delete draft {draft['name']}: {str(e)}",
                "Draft Cleanup Error",
            )

    if deleted_count > 0:
        frappe.db.commit()

    return {
        "deleted": deleted_count,
        "message": f"Cleaned up {deleted_count} old draft invoices",
    }


# ==========================================
# Return Invoice Management
# ==========================================


@frappe.whitelist()
def get_returnable_invoices(limit=50):
    """Get list of invoices that have items available for return."""
    # Performance: Use SQL aggregation to calculate returned quantities in one query
    # This eliminates N+1 queries by joining return invoices and aggregating in the database

    query = """
        SELECT
            si.name,
            si.customer,
            si.customer_name,
            si.posting_date,
            si.grand_total,
            si.status,
            COALESCE(SUM(CASE WHEN ret_item.qty IS NOT NULL THEN ABS(ret_item.qty) ELSE 0 END), 0) as total_returned_qty,
            COALESCE(SUM(CASE WHEN si_item.qty IS NOT NULL THEN si_item.qty ELSE 0 END), 0) as total_original_qty
        FROM `tabSales Invoice` si
        LEFT JOIN `tabSales Invoice Item` si_item ON si_item.parent = si.name
        LEFT JOIN `tabSales Invoice` ret_si ON ret_si.return_against = si.name
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        LEFT JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
            AND (ret_item.sales_invoice_item = si_item.name OR ret_item.item_code = si_item.item_code)
        WHERE si.docstatus = 1
            AND si.is_return = 0
            AND si.is_pos = 1
        GROUP BY si.name
        HAVING total_original_qty > total_returned_qty
        ORDER BY si.posting_date DESC, si.creation DESC
        LIMIT %s
    """

    returnable_invoices = frappe.db.sql(query, [cint(limit)], as_dict=1)

    return returnable_invoices


@frappe.whitelist()
def get_invoice_for_return(invoice_name):
    """Get invoice with return tracking - calculates remaining qty for each item."""
    if not frappe.db.exists("Sales Invoice", invoice_name):
        frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

    # Get the original invoice
    invoice = frappe.get_doc("Sales Invoice", invoice_name)

    # Performance: Use SQL aggregation to calculate returned quantities in one query
    # This eliminates N+1 queries by aggregating all return items at once
    returned_qty_query = """
        SELECT
            COALESCE(ret_item.sales_invoice_item, ret_item.item_code) as key_field,
            SUM(ABS(ret_item.qty)) as returned_qty
        FROM `tabSales Invoice` ret_si
        INNER JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
        WHERE ret_si.return_against = %s
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        GROUP BY key_field
    """

    returned_qty_results = frappe.db.sql(returned_qty_query, [invoice_name], as_dict=1)
    returned_qty = {row["key_field"]: row["returned_qty"] for row in returned_qty_results}

    # Calculate remaining quantities
    invoice_dict = invoice.as_dict()
    updated_items = []

    for item in invoice_dict.get("items", []):
        # Check how much has been returned using the item's name (row ID)
        already_returned = returned_qty.get(item.name, 0)
        remaining_qty = item.qty - already_returned

        if remaining_qty > 0:
            item_copy = item.copy()
            item_copy["original_qty"] = item.qty
            item_copy["qty"] = remaining_qty
            item_copy["already_returned"] = already_returned
            updated_items.append(item_copy)

    invoice_dict["items"] = updated_items
    return invoice_dict


@frappe.whitelist()
def search_invoices_for_return(
    invoice_name=None,
    company=None,
    customer_name=None,
    customer_id=None,
    mobile_no=None,
    from_date=None,
    to_date=None,
    min_amount=None,
    max_amount=None,
    page=1,
    doctype="Sales Invoice",
):
    """Search for invoices that can be returned with pagination."""
    # Start with base filters
    filters = {
        "docstatus": 1,
        "is_return": 0,
    }

    if company:
        filters["company"] = company

    # Convert page to integer
    if page and isinstance(page, str):
        page = int(page)
    else:
        page = 1

    # Items per page
    page_length = 100
    start = (page - 1) * page_length

    # Add invoice name filter
    if invoice_name:
        filters["name"] = ["like", f"%{invoice_name}%"]

    # Add date range filters
    if from_date:
        filters["posting_date"] = [">=", from_date]

    if to_date:
        if "posting_date" in filters:
            filters["posting_date"] = ["between", [from_date, to_date]]
        else:
            filters["posting_date"] = ["<=", to_date]

    # Add amount filters
    if min_amount:
        filters["grand_total"] = [">=", float(min_amount)]

    if max_amount:
        if "grand_total" in filters:
            filters["grand_total"] = ["between", [float(min_amount), float(max_amount)]]
        else:
            filters["grand_total"] = ["<=", float(max_amount)]

    # If any customer search criteria is provided, find matching customers
    customer_ids = []
    if customer_name or customer_id or mobile_no:
        conditions = []
        params = {}

        if customer_name:
            conditions.append("customer_name LIKE %(customer_name)s")
            params["customer_name"] = f"%{customer_name}%"

        if customer_id:
            conditions.append("name LIKE %(customer_id)s")
            params["customer_id"] = f"%{customer_id}%"

        if mobile_no:
            conditions.append("mobile_no LIKE %(mobile_no)s")
            params["mobile_no"] = f"%{mobile_no}%"

        where_clause = " OR ".join(conditions)
        customer_query = f"""
			SELECT name
			FROM `tabCustomer`
			WHERE {where_clause}
			LIMIT 100
		"""

        customers = frappe.db.sql(customer_query, params, as_dict=True)
        customer_ids = [c.name for c in customers]

        if customer_ids:
            filters["customer"] = ["in", customer_ids]
        elif any([customer_name, customer_id, mobile_no]):
            return {"invoices": [], "has_more": False}

    # Count total invoices
    total_count_query = frappe.get_list(
        doctype,
        filters=filters,
        fields=["count(name) as total_count"],
        as_list=False,
    )
    total_count = total_count_query[0].total_count if total_count_query else 0

    # Get invoices with pagination
    invoices_list = frappe.get_list(
        doctype,
        filters=filters,
        fields=["name"],
        limit_start=start,
        limit_page_length=page_length,
        order_by="posting_date desc, name desc",
    )

    if not invoices_list:
        return {"invoices": [], "has_more": False}

    # Performance: Batch query all returned quantities for all invoices at once
    # This eliminates N+1 queries by aggregating return data in a single SQL call
    invoice_names = [inv["name"] for inv in invoices_list]

    returned_qty_query = """
        SELECT
            ret_si.return_against as invoice_name,
            ret_item.item_code,
            SUM(ABS(ret_item.qty)) as returned_qty
        FROM `tabSales Invoice` ret_si
        INNER JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
        WHERE ret_si.return_against IN %s
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        GROUP BY ret_si.return_against, ret_item.item_code
    """

    returned_qty_results = frappe.db.sql(returned_qty_query, [invoice_names], as_dict=1)

    # Build a map of invoice_name -> {item_code: returned_qty}
    returned_qty_map = {}
    for row in returned_qty_results:
        inv_name = row["invoice_name"]
        if inv_name not in returned_qty_map:
            returned_qty_map[inv_name] = {}
        returned_qty_map[inv_name][row["item_code"]] = row["returned_qty"]

    # Process and return results
    data = []

    for invoice in invoices_list:
        invoice_doc = frappe.get_doc(doctype, invoice.name)
        returned_qty = returned_qty_map.get(invoice.name, {})

        if returned_qty:
            # Filter items with remaining qty
            filtered_items = []
            for item in invoice_doc.items:
                already_returned = returned_qty.get(item.item_code, 0)
                remaining_qty = item.qty - already_returned

                if remaining_qty > 0:
                    new_item = item.as_dict().copy()
                    new_item["qty"] = remaining_qty
                    new_item["amount"] = remaining_qty * item.rate
                    if item.get("stock_qty"):
                        new_item["stock_qty"] = (
                            item.stock_qty / item.qty * remaining_qty
                            if item.qty
                            else remaining_qty
                        )
                    filtered_items.append(frappe._dict(new_item))

            if filtered_items:
                filtered_invoice = frappe.get_doc(doctype, invoice.name)
                filtered_invoice.items = filtered_items
                data.append(filtered_invoice)
        else:
            data.append(invoice_doc)

    # Check if there are more results
    has_more = (start + page_length) < total_count

    return {"invoices": data, "has_more": has_more}


# ==========================================
# Legacy/Helper Functions
# ==========================================


@frappe.whitelist()
def apply_offers(invoice_data, selected_offers=None):
    """Calculate and apply promotional offers using ERPNext Pricing Rules.

    Args:
            invoice_data (str | dict): Sales Invoice payload used for offer evaluation.
            selected_offers (str | list | None): Optional collection of Pricing Rule names.
                    When provided, results are filtered to only include these rules.
                    ERPNext handles all conflict resolution based on priority.
    """
    try:
        if isinstance(invoice_data, str):
            invoice_data = json.loads(invoice_data or "{}")

        invoice = frappe._dict(invoice_data or {})
        items = invoice.get("items") or []

        if isinstance(selected_offers, str):
            try:
                selected_offers = json.loads(selected_offers)
            except ValueError:
                selected_offers = [selected_offers]

        if isinstance(selected_offers, (list, tuple, set)):
            selected_offer_names = {
                cstr(name) for name in selected_offers if cstr(name)
            }
        else:
            selected_offer_names = set()

        if not items:
            return {"items": []}

        # --- POS Offer records (tabPOS Offer) ---
        # These are custom offer records managed in POS Next. They are applied
        # directly here without going through the ERPNext pricing engine.
        pos_offer_names = set()
        pricing_rule_names = set()
        if selected_offer_names:
            existing_pos_offers = {
                r.name for r in frappe.get_all(
                    "POS Offer",
                    filters={"name": ["in", list(selected_offer_names)]},
                    fields=["name"],
                )
            }
            pos_offer_names = selected_offer_names & existing_pos_offers
            pricing_rule_names = selected_offer_names - pos_offer_names
        else:
            pricing_rule_names = selected_offer_names

        if pricing_rule_names:
            selected_rule_records = frappe.get_all(
                "Pricing Rule",
                filters={"name": ["in", list(pricing_rule_names)]},
                fields=["name", "promotional_scheme", "promotional_scheme_id"],
            )
            active_slab_ids = {
                row.name
                for doctype in (
                    "Promotional Scheme Price Discount",
                    "Promotional Scheme Product Discount",
                )
                for row in frappe.get_all(doctype, filters={"disable": 0}, fields=["name"])
            }
            pricing_rule_names = {
                row.name
                for row in selected_rule_records
                if not row.promotional_scheme
                or row.promotional_scheme_id in active_slab_ids
            }
            selected_offer_names = pos_offer_names | pricing_rule_names

        prepared_items_for_pos_offers = [frappe._dict(row) for row in items]
        applied_pos_offer_rules = set()

        for offer_name in sorted(pos_offer_names):
            pos_offer = frappe.get_cached_doc("POS Offer", offer_name)
            if pos_offer.disable:
                continue

            apply_on = pos_offer.apply_on or "Transaction"
            discount_type = pos_offer.discount_type or "Discount Percentage"
            discount_pct = flt(pos_offer.discount_percentage)
            discount_amt = flt(pos_offer.discount_amount)
            fixed_rate = flt(pos_offer.rate)
            offer_applied = False

            for item_doc in prepared_items_for_pos_offers:
                item_code = item_doc.get("item_code")
                if not item_code:
                    continue

                # Check eligibility based on apply_on
                if apply_on == "Item Code" and item_code != pos_offer.item:
                    continue
                elif apply_on == "Item Group":
                    ig = item_doc.get("item_group") or frappe.get_cached_value("Item", item_code, "item_group")
                    if ig != pos_offer.item_group:
                        continue
                elif apply_on == "Brand":
                    brand = item_doc.get("brand") or frappe.get_cached_value("Item", item_code, "brand")
                    if brand != pos_offer.brand:
                        continue
                # "Transaction" applies to all items

                qty = flt(item_doc.get("qty") or item_doc.get("quantity") or 0)
                plr = flt(item_doc.get("price_list_rate") or item_doc.get("rate") or 0)

                if discount_type == "Discount Percentage" and discount_pct:
                    item_doc.discount_percentage = discount_pct
                    item_doc.discount_amount = plr * qty * discount_pct / 100
                elif discount_type == "Discount Amount" and discount_amt:
                    item_doc.discount_amount = discount_amt * qty
                    item_doc.discount_percentage = (discount_amt / plr * 100) if plr else 0
                elif discount_type == "Fixed Rate" and fixed_rate is not None:
                    item_doc.rate = fixed_rate
                    item_doc.discount_percentage = ((plr - fixed_rate) / plr * 100) if plr else 0
                    item_doc.discount_amount = (plr - fixed_rate) * qty

                item_doc.setdefault("pricing_rules", [])
                if offer_name not in item_doc["pricing_rules"]:
                    item_doc["pricing_rules"].append(offer_name)
                item_doc.posa_offers = pos_offer.title
                item_doc.custom_pos_offer_type = pos_offer.offer_type
                item_doc.posa_offer_applied = 1
                offer_applied = True

            if offer_applied:
                applied_pos_offer_rules.add(offer_name)

        # If only POS Offer names were selected (no Pricing Rules), return early
        if selected_offer_names and not pricing_rule_names:
            return {
                "items": [dict(i) for i in prepared_items_for_pos_offers],
                "free_items": [],
                "applied_pricing_rules": sorted(applied_pos_offer_rules),
            }

        if not invoice.get("pos_profile") or not erpnext_apply_pricing_rule:
            # Either no POS profile supplied or ERPNext promotional engine unavailable
            return {
                "items": [dict(i) for i in prepared_items_for_pos_offers],
                "free_items": [],
                "applied_pricing_rules": sorted(applied_pos_offer_rules),
            }

        profile = frappe.get_doc("POS Profile", invoice.get("pos_profile"))

        pricing_items = []
        index_map = []
        # Use prepared_items_for_pos_offers so any POS Offer discounts already
        # applied above are preserved when the ERPNext engine runs too.
        prepared_items = prepared_items_for_pos_offers

        for idx, item in enumerate(prepared_items):
            item_code = item.get("item_code")
            qty = flt(item.get("qty") or item.get("quantity") or 0)

            if not item_code or qty <= 0:
                continue

            try:
                cached = frappe.get_cached_value(
                    "Item",
                    item_code,
                    ["item_name", "item_group", "brand", "stock_uom"],
                    as_dict=1,
                )
            except frappe.DoesNotExistError:
                cached = None

            conversion_factor = flt(item.get("conversion_factor") or 1) or 1
            price_list_rate = flt(item.get("price_list_rate") or item.get("rate") or 0)

            pricing_items.append(
                frappe._dict(
                    {
                        "doctype": "Sales Invoice Item",
                        "name": item.get("name") or f"POS-{idx}",
                        "item_code": item_code,
                        "item_name": (
                            cached.item_name if cached else item.get("item_name")
                        ),
                        "item_group": (
                            cached.item_group if cached else item.get("item_group")
                        ),
                        "brand": (cached.brand if cached else item.get("brand")),
                        "qty": qty,
                        "stock_qty": qty * conversion_factor,
                        "conversion_factor": conversion_factor,
                        "uom": item.get("uom")
                        or item.get("stock_uom")
                        or (cached.stock_uom if cached else None),
                        "stock_uom": item.get("stock_uom")
                        or (cached.stock_uom if cached else None),
                        "price_list_rate": price_list_rate,
                        "base_price_list_rate": price_list_rate,
                        "rate": flt(item.get("rate") or price_list_rate),
                        "base_rate": flt(item.get("rate") or price_list_rate),
                        "discount_percentage": 0,
                        "discount_amount": 0,
                        "warehouse": item.get("warehouse") or profile.warehouse,
                        "parenttype": invoice.get("doctype") or "Sales Invoice",
                    }
                )
            )
            index_map.append(idx)

            # Clear previously applied promotional metadata if the
            # current quantity can no longer satisfy the rule.
            item.discount_percentage = 0
            item.discount_amount = 0
            item.pricing_rules = []
            item.applied_promotional_schemes = []

        if not pricing_items:
            return {"items": items}

        company_currency = frappe.get_cached_value(
            "Company", profile.company, "default_currency"
        )

        # Get customer details if customer is provided
        customer = invoice.get("customer")
        customer_group = invoice.get("customer_group")
        territory = invoice.get("territory")

        if customer and not customer_group:
            # Fetch customer_group from customer
            try:
                customer_data = frappe.get_cached_value(
                    "Customer", customer, ["customer_group", "territory"], as_dict=1
                )
                if customer_data:
                    customer_group = customer_data.get("customer_group")
                    if not territory:
                        territory = customer_data.get("territory")
            except Exception:
                pass

        # If still no customer_group, use default
        if not customer_group:
            customer_group = "All Customer Groups"

        pricing_args = frappe._dict(
            {
                "doctype": invoice.get("doctype") or "Sales Invoice",
                "name": invoice.get("name") or "POS-INVOICE",
                "company": profile.company,
                "transaction_date": invoice.get("posting_date") or nowdate(),
                "posting_date": invoice.get("posting_date") or nowdate(),
                "currency": invoice.get("currency")
                or profile.get("currency")
                or company_currency,
                "conversion_rate": flt(invoice.get("conversion_rate") or 1) or 1,
                "plc_conversion_rate": flt(invoice.get("plc_conversion_rate") or 1)
                or 1,
                "price_list": invoice.get("price_list")
                or profile.get("selling_price_list"),
                "customer": customer,
                "customer_group": customer_group,
                "territory": territory,
                "pricing_rule_names": sorted(pricing_rule_names),
                "items": pricing_items,
            }
        )

        # Call ERPNext pricing engine - it handles all conflicts based on priority
        pricing_doc = frappe.get_doc(dict(pricing_args))
        category_args = frappe._dict(dict(pricing_args))
        pricing_results = erpnext_apply_pricing_rule(pricing_args, doc=pricing_doc) or []
        from pos_next.api.category_pricing import apply_category_pricing
        pricing_results = apply_category_pricing(
            category_args, pricing_doc, pricing_results or [None] * len(pricing_doc.items)
        )

        if not pricing_results:
            return {"items": items}

        raw_rule_names = set()
        for result in pricing_results:
            if not result:
                continue
            rules = []
            if erpnext_get_applied_pricing_rules:
                rules = erpnext_get_applied_pricing_rules(result.get("pricing_rules"))
            else:
                raw_rules = result.get("pricing_rules") or []
                if isinstance(raw_rules, str):
                    if raw_rules.startswith("["):
                        rules = json.loads(raw_rules)
                    else:
                        rules = [r.strip() for r in raw_rules.split(",") if r.strip()]
                elif isinstance(raw_rules, (list, tuple, set)):
                    rules = list(raw_rules)
            raw_rule_names.update(rules)

        rule_map = {}
        if raw_rule_names:
            rule_records = frappe.get_all(
                "Pricing Rule",
                filters={"name": ["in", list(raw_rule_names)]},
                fields=[
                    "name",
                    "promotional_scheme",
                    "coupon_code_based",
                    "promotional_scheme_id",
                    "price_or_product_discount",
                ],
            )
            for record in rule_records:
                # Both promotional-scheme rules and standalone Pricing Rules can be selected.
                # Coupon-based rules belong to the separate coupon flow.
                if not record.coupon_code_based:
                    rule_map[record.name] = record

        if selected_offer_names:
            # Restrict available rules to the ones explicitly selected from the UI.
            rule_map = {
                name: details
                for name, details in rule_map.items()
                if name in selected_offer_names
            }

        if not rule_map:
            return {"items": items}

        applied_rules = set()
        free_items = []

        for result, item_index in zip(pricing_results, index_map):
            if not result:
                continue

            if erpnext_get_applied_pricing_rules:
                rule_names = erpnext_get_applied_pricing_rules(
                    result.get("pricing_rules")
                )
            else:
                raw_rules = result.get("pricing_rules") or []
                if isinstance(raw_rules, str):
                    if raw_rules.startswith("["):
                        rule_names = json.loads(raw_rules)
                    else:
                        rule_names = [
                            r.strip() for r in raw_rules.split(",") if r.strip()
                        ]
                elif isinstance(raw_rules, (list, tuple, set)):
                    rule_names = list(raw_rules)
                else:
                    rule_names = []

            applicable_rule_names = [
                name for name in rule_names or [] if name in rule_map
            ]

            if not applicable_rule_names:
                continue

            applied_rules.update(applicable_rule_names)

            item_doc = prepared_items[item_index]
            qty = flt(item_doc.get("qty") or item_doc.get("quantity") or 0)
            price_list_rate = flt(
                result.get("price_list_rate")
                or item_doc.get("price_list_rate")
                or item_doc.get("rate")
                or 0
            )

            # Get discount from result or fetch from pricing rule
            discount_percentage = flt(result.get("discount_percentage") or 0)
            per_unit_discount = flt(result.get("discount_amount") or 0)

            # If ERPNext didn't calculate discount (validate_applied_rule=1),
            # we need to fetch and apply it manually
            if (
                not discount_percentage
                and not per_unit_discount
                and applicable_rule_names
            ):
                for rule_name in applicable_rule_names:
                    rule_doc = rule_map.get(rule_name)
                    if not rule_doc:
                        continue

                    # Fetch full pricing rule to get discount values
                    full_rule = frappe.get_cached_doc("Pricing Rule", rule_name)

                    if (
                        full_rule.rate_or_discount == "Discount Percentage"
                        and full_rule.discount_percentage
                    ):
                        discount_percentage += flt(full_rule.discount_percentage)
                    elif (
                        full_rule.rate_or_discount == "Discount Amount"
                        and full_rule.discount_amount
                    ):
                        per_unit_discount += flt(full_rule.discount_amount)
                    elif full_rule.rate_or_discount == "Rate" and full_rule.rate:
                        # Apply fixed rate
                        price_list_rate = flt(full_rule.rate)

            line_discount_amount = 0
            if discount_percentage and qty and price_list_rate:
                line_discount_amount = price_list_rate * qty * discount_percentage / 100
            elif per_unit_discount and qty:
                line_discount_amount = per_unit_discount * qty
            else:
                line_discount_amount = per_unit_discount

            if (
                not discount_percentage
                and line_discount_amount
                and qty
                and price_list_rate
            ):
                base_amount = price_list_rate * qty
                if base_amount:
                    discount_percentage = (line_discount_amount / base_amount) * 100

            item_doc.discount_percentage = discount_percentage
            item_doc.discount_amount = line_discount_amount
            item_doc.price_list_rate = price_list_rate
            item_doc.rate = flt(item_doc.get("rate") or price_list_rate)
            item_doc.pricing_rules = applicable_rule_names

            item_doc.applied_promotional_schemes = list(
                {
                    rule_map[name].promotional_scheme
                    for name in applicable_rule_names
                    if rule_map[name].promotional_scheme
                }
            )

            for free_item in result.get("free_item_data") or []:
                rule_name = free_item.get("pricing_rules")
                if not rule_name or rule_name not in rule_map:
                    continue
                free_item_doc = frappe._dict(free_item)
                free_item_doc.applied_promotional_scheme = rule_map[
                    rule_name
                ].promotional_scheme
                free_items.append(free_item_doc)

        return {
            "items": [dict(item) for item in prepared_items],
            "free_items": [dict(item) for item in free_items],
            "applied_pricing_rules": sorted(applied_rules | applied_pos_offer_rules),
        }
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Apply Offers Error")
        frappe.throw(_("Error applying offers: {0}").format(str(e)))
