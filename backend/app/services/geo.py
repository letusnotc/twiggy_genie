"""Delivery ETA = prep time + travel time from the restaurant to the user."""

import math

AVG_SPEED_KMH = 20.0  # city traffic
HANDLING_MINUTES = 5  # pickup + handover


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle (haversine) distance."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> int:
    # shortcut: straight line at a fixed speed; swap for a routing API if accuracy matters
    return math.ceil(km / AVG_SPEED_KMH * 60) + HANDLING_MINUTES


def eta_minutes(prep_minutes: int, km: float) -> int:
    return prep_minutes + travel_minutes(km)
