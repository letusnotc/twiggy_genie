"""REST face of the commerce services. The MCP tools call the same services."""

import asyncio
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import db as db_module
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
    UsualOut,
)
from app.db import get_db
from app.services import cart, catalog, orders

router = APIRouter(prefix="/api", tags=["commerce"])

WATCH_RECHECK_S = 15.0  # also re-read this often, to notice a cancellation made elsewhere
WATCH_MAX_S = 300.0  # then close; EventSource reconnects, which checks the token again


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


@router.get("/orders/usual")
def get_usual(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> UsualOut:
    return orders.usual(db, p.user)


@router.get("/orders/{order_id}")
def track_order(
    order_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> OrderOut:
    return orders.track(db, p.user, order_id)


@router.get("/orders/{order_id}/events")
def order_events(
    order_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> StreamingResponse:
    """Server-Sent Events: `order` now and on every change, until delivered or cancelled."""
    orders.track(db, p.user, order_id)  # a wrong id gets a real 404 before streaming starts
    db.close()  # give the connection back: this request stays open for minutes
    sessions = db_module.get_sessionmaker()

    def read() -> tuple[OrderOut, float | None]:
        with sessions() as s:
            return orders.watch(s, p.user, order_id)

    async def events() -> AsyncIterator[str]:
        sent: tuple[str, int] | None = None
        closes_at = time.monotonic() + WATCH_MAX_S
        while time.monotonic() < closes_at:
            order, wait = await run_in_threadpool(read)
            now = (order.status, order.eta_minutes_remaining)
            # the comment line keeps idle proxies from closing the connection
            yield (
                f"event: order\ndata: {order.model_dump_json()}\n\n" if now != sent else ": ok\n\n"
            )
            sent = now
            if wait is None:
                return
            await asyncio.sleep(min(wait + 0.05, WATCH_RECHECK_S))

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)
) -> OrderOut:
    return orders.cancel(db, p.user, order_id)
