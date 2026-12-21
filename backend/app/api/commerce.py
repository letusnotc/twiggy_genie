"""REST face of the commerce services. The MCP tools call the same services."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import Principal, current_principal
from app.commerce_schemas import (
    AddToCartIn,
    CartOut,
    MenuOut,
    OrderOut,
    PlaceOrderIn,
    PreviewIn,
    PreviewOut,
    SearchIn,
    SearchOut,
    SetQuantityIn,
)
from app.db import get_db
from app.services import cart, catalog, orders

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
def search_restaurants(
    f: SearchIn = Query(),
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> SearchOut:
    return catalog.search(db, p.user, f)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    max_eta_minutes: int | None = Query(None, ge=1, le=240),
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> MenuOut:
    return catalog.menu(db, p.user, restaurant_id, max_eta_minutes)


@router.get("/cart")
def view_cart(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> CartOut:
    return cart.view(db, p.user)


@router.post("/cart/items")
def add_to_cart(
    body: AddToCartIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> CartOut:
    return cart.add(db, p.user, body)


@router.put("/cart/items")
def set_quantity(
    body: SetQuantityIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> CartOut:
    return cart.set_quantity(db, p.user, body)


@router.delete("/cart")
def clear_cart(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> CartOut:
    return cart.clear(db, p.user)


@router.post("/orders/preview")
def preview_order(
    body: PreviewIn | None = None,
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> PreviewOut:
    b = body or PreviewIn()
    return orders.preview(db, p.user, b.avoid_allergens, b.max_total or None)


@router.post("/orders", status_code=201)
def place_order(
    body: PlaceOrderIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> OrderOut:
    return orders.place(db, p.user, body)


@router.get("/orders")
def list_orders(
    p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> list[OrderOut]:
    return orders.list_orders(db, p.user)


@router.get("/orders/{order_id}")
def track_order(
    order_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> OrderOut:
    return orders.track(db, p.user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> OrderOut:
    return orders.cancel(db, p.user, order_id)
