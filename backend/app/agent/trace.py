"""One plain sentence per tool call, for the "What Genie did" list in the chat.

Built from structured fields only: restaurant-supplied text (`*_untrusted`) never gets in.
"""

import re
from typing import Any


def _plural(n: int, word: str, ending: str = "s") -> str:
    return f"{n} {word}{'' if n == 1 else ending}"


def _search(args: dict[str, Any], d: dict[str, Any]) -> str:
    what = str(args.get("query") or args.get("cuisine") or "food near you")
    limits = [
        text
        for text, on in (
            ("veg only", args.get("veg_only")),
            (f"under ₹{args.get('max_price')}", args.get("max_price")),
            (f"within {args.get('max_eta_minutes')} min", args.get("max_eta_minutes")),
            (f"rated {args.get('min_rating')}+", args.get("min_rating")),
            (
                f"without {', '.join(args.get('avoid_allergens') or [])}",
                args.get("avoid_allergens"),
            ),
        )
        if on
    ]
    text = f"Searched for {', '.join([what, *limits])} → "
    text += _plural(len(d["results"]), "restaurant") if d["results"] else "nothing found"
    if d.get("unmatched_terms"):
        text += f" (not on Twiggy: {', '.join(d['unmatched_terms'])})"
    return text


def _cart(d: dict[str, Any]) -> str:
    if not d["items"]:
        return "cart is empty"
    return f"cart has {_plural(d['item_count'], 'item')}, ₹{d['total']}"


def _in_cart(args: dict[str, Any], d: dict[str, Any]) -> str:
    return next((i["name"] for i in d["items"] if i["dish_id"] == args.get("dish_id")), "a dish")


def _done(name: str, args: dict[str, Any], d: dict[str, Any]) -> str:
    match name:
        case "get_profile":
            avoids = f", avoiding {', '.join(d['allergens'])}" if d["allergens"] else ""
            return f"Checked your profile: {d['diet']}{avoids}, {d['city']}"
        case "search_restaurants":
            return _search(args, d)
        case "get_menu":
            text = f"Read the menu of {d['restaurant']['name']} → "
            text += _plural(len(d["dishes"]), "dish", "es")
            hidden = d["hidden_for_your_profile"]
            return text + (f", {hidden} hidden by your diet or allergies" if hidden else "")
        case "get_usual":
            return (
                f"Looked at your past orders → {d['restaurant_name']}, "
                f"ordered {_plural(d['times_ordered'], 'time')}"
            )
        case "add_to_cart":
            return f"Added {args.get('quantity') or 1} × {_in_cart(args, d)} → {_cart(d)}"
        case "update_cart_item" if not args.get("quantity"):
            return f"Removed a dish → {_cart(d)}"
        case "update_cart_item":
            return f"Changed {_in_cart(args, d)} to {args['quantity']} → {_cart(d)}"
        case "clear_cart":
            return "Emptied your cart"
        case "view_cart":
            return f"Checked your cart → {_cart(d)}"
        case "preview_order":
            return f"Re-checked diet, allergies and price → ₹{d['total']}, {d['eta_minutes']} min"
        case "track_order":
            status = str(d["status"]).replace("_", " ").lower()
            return f"Checked your order from {d['restaurant_name']} → {status}"
        case "cancel_order":
            return f"Cancelled your order from {d['restaurant_name']}"
        case _:
            return name.replace("_", " ").capitalize()


def describe(name: str, args: dict[str, Any], ok: bool, data: dict[str, Any]) -> str:
    if ok:
        return _done(name, args, data)
    # Refusals read "code: message"; anything else (e.g. bad arguments) is internal detail.
    m = re.match(r"([a-z_]+): (.+)", str(data.get("error", "")))
    if not m:
        return f"{name.replace('_', ' ').capitalize()} didn't work"
    if m[1] == "cart_has_other_restaurant":  # its message also explains a tool argument
        return "Refused: your cart has dishes from another restaurant"
    return f"Refused: {m[2][:200]}"
