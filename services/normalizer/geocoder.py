"""Ward geocoder using GeoJSON polygon lookup (ray-casting)."""

import json
from pathlib import Path
from typing import Any


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


class WardGeocoder:
    """Resolves (latitude, longitude) to ward_id and ward_name."""

    def __init__(self, geojson_path: Path = Path("data/geo/wards.geojson")) -> None:
        self.wards: list[dict[str, Any]] = []
        if geojson_path.exists():
            data = json.loads(geojson_path.read_text(encoding="utf-8"))
            self.wards = data.get("features", [])

    def lookup(self, latitude: float, longitude: float) -> tuple[str | None, str | None]:
        """Return (ward_id, ward_name) for the containing ward polygon."""
        for feat in self.wards:
            geom = feat.get("geometry", {})
            props = feat.get("properties", {})
            gtype = geom.get("type")
            coords = geom.get("coordinates", [])
            if gtype == "Polygon" and coords:
                if _point_in_ring(longitude, latitude, coords[0]):
                    return props.get("ward_id"), props.get("name")
            elif gtype == "MultiPolygon" and coords:
                for poly in coords:
                    if poly and _point_in_ring(longitude, latitude, poly[0]):
                        return props.get("ward_id"), props.get("name")
        return None, None
