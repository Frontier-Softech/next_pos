"""POS-only evaluation of custom Item Category pricing rules."""

import json

import frappe
from frappe.utils import flt


def apply_category_pricing(args, doc, results):
    from erpnext.accounts.doctype.pricing_rule.pricing_rule import apply_price_discount_rule
    from erpnext.accounts.doctype.pricing_rule.utils import (
        _get_tree_conditions,
        filter_pricing_rule_based_on_condition,
        filter_pricing_rules_for_qty_amount,
        get_other_conditions,
        get_product_discount_rule,
    )

    if not frappe.db.exists("DocType", "Pricing Rule Item Category"):
        return results

    values = {}
    conditions = get_other_conditions("", values, args)
    warehouse = _get_tree_conditions(args, "Warehouse", "`tabPricing Rule`")
    if warehouse:
        conditions += " and " + warehouse
    values["price_list"] = args.get("price_list") or ""
    conditions += " and ifnull(`tabPricing Rule`.for_price_list, '') in (%(price_list)s, '')"
    selected = args.get("pricing_rule_names") or []
    if selected:
        values["selected"] = selected
        conditions += " and `tabPricing Rule`.name in %(selected)s"
    rules = frappe.db.sql(
        """select `tabPricing Rule`.* from `tabPricing Rule`
        where apply_on = 'Item Category' and disable = 0 and selling = 1
        and ifnull(coupon_code_based, 0) = 0 """ + conditions +
        " order by priority desc, name", values, as_dict=True,
    )
    rules = filter_pricing_rule_based_on_condition(rules, doc)
    if not rules:
        return results

    parents = list({r.name for r in rules} | {r.promotional_scheme for r in rules if r.promotional_scheme})
    categories = {}
    for row in frappe.get_all("Pricing Rule Item Category", filters={"parent": ["in", parents]}, fields=["parent", "item_category", "uom"]):
        categories.setdefault(row.parent, []).append(row)

    item_categories = {
        item.item_code: frappe.get_cached_value("Item", item.item_code, "custom_item_category")
        for item in doc.items
    }
    for index, item in enumerate(doc.items):
        context = frappe._dict(dict(args))
        context.update(item.as_dict())
        context.transaction_type = "selling"
        result = frappe._dict(results[index] or {})
        result.setdefault("item_code", item.item_code)
        result.setdefault("free_item_data", [])
        applied = json.loads(result.get("pricing_rules") or "[]")
        for rule in rules:
            rows = categories.get(rule.promotional_scheme) or categories.get(rule.name, [])
            matches = [row for row in rows if row.item_category == item_categories[item.item_code] and (not row.uom or row.uom == item.uom)]
            if not matches or (rule.currency and rule.currency != args.currency):
                continue
            candidate = frappe._dict(dict(rule))
            candidate.item_code = item.item_code
            candidate.uom = matches[0].uom
            quantity = flt(item.stock_qty)
            amount = flt(item.qty) * flt(item.price_list_rate)
            if rule.mixed_conditions:
                codes = {row.item_category for row in rows}
                matching_items = [row for row in doc.items if item_categories[row.item_code] in codes]
                quantity = sum(flt(row.stock_qty) for row in matching_items)
                amount = sum(flt(row.qty) * flt(row.price_list_rate) for row in matching_items)
            if not filter_pricing_rules_for_qty_amount(quantity, amount, [candidate], context):
                continue
            if rule.is_cumulative or rule.apply_rule_on_other:
                frappe.throw("POS Item Category offers do not support cumulative or apply-on-other rules.")
            if rule.price_or_product_discount == "Price":
                apply_price_discount_rule(candidate, result, context)
            else:
                get_product_discount_rule(candidate, result, context, doc)
            applied.append(rule.name)
        result.pricing_rules = json.dumps(list(dict.fromkeys(applied)))
        results[index] = result
    return results
