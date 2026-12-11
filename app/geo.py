from math import radians, sin, cos, asin, sqrt

def km(lat1, lng1, lat2, lng2):
    """Great-circle distance in km (haversine)."""
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lng2 - lng1) / 2) ** 2
    return 6371.0088 * 2 * asin(sqrt(a))
