"""Generate synthetic ward GeoJSON polygons and sensitive places."""

import json
from pathlib import Path
from typing import Any


BASE_LAT = 17.6800
BASE_LON = 83.1800
LAT_STEP = 0.040
LON_STEP = 0.060

WARD_NAMES = [
    "Dwaraka Nagar",
    "Maddilapalem",
    "Gopalapatnam",
    "MVP Colony",
    "Jagadamba Junction",
    "Beach Road",
    "Seethammadhara",
    "Lawson Bay",
    "Rushikonda",
    "Gajuwaka",
    "NAD Junction",
    "Madhurawada",
]


def generate_wards(output_dir: Path) -> dict[str, Any]:
    """Generate a 3x4 grid of synthetic ward polygons in GeoJSON format."""
    features = []
    idx = 0
    for row in range(3):
        for col in range(4):
            ward_id = f"W{idx + 1:02d}"
            min_lat = round(BASE_LAT + row * LAT_STEP, 6)
            max_lat = round(min_lat + LAT_STEP, 6)
            min_lon = round(BASE_LON + col * LON_STEP, 6)
            max_lon = round(min_lon + LON_STEP, 6)

            coords = [[
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]]
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "ward_id": ward_id,
                        "name": WARD_NAMES[idx],
                        "population": 45000 + idx * 5200,
                    },
                    "geometry": {"type": "Polygon", "coordinates": coords},
                }
            )
            idx += 1

    geojson = {"type": "FeatureCollection", "features": features}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "wards.geojson").write_text(
        json.dumps(geojson, indent=2), encoding="utf-8"
    )
    return geojson


def generate_sensitive_places(output_dir: Path) -> list[dict[str, Any]]:
    """Generate schools, hospitals, and fire stations inside the ward grid."""
    places = [
        ("SP01", "King George Hospital", "hospital", "W01", 17.7045, 83.2975),
        ("SP02", "St. Aloysius Anglo Indian High School", "school", "W01", 17.7120, 83.3040),
        ("SP03", "Apollo Health City Visakhapatnam", "hospital", "W02", 17.7240, 83.3180),
        ("SP04", "MVP Public School", "school", "W04", 17.7340, 83.3070),
        ("SP05", "Gajuwaka Fire Station", "fire_station", "W10", 17.6920, 83.2200),
        ("SP06", "Andhra Medical College", "hospital", "W05", 17.7090, 83.3100),
        ("SP07", "Maddilapalem Municipal School", "school", "W02", 17.7260, 83.3180),
        ("SP08", "Care Hospital Ramnagar", "hospital", "W07", 17.7210, 83.2920),
        ("SP09", "Chinmaya Mission School", "school", "W08", 17.7300, 83.3260),
        ("SP10", "Anakapalli Government Hospital", "hospital", "W11", 17.6850, 83.0100),
        ("SP11", "Madhurawada Fire Station", "fire_station", "W12", 17.8050, 83.3520),
        ("SP12", "Gitam Institute Academy", "school", "W12", 17.7800, 83.3580),
        ("SP13", "NAD Government Hospital", "hospital", "W11", 17.7520, 83.2300),
        ("SP14", "Rushikonda Primary School", "school", "W09", 17.7900, 83.3820),
        ("SP15", "SevenHills Hospital", "hospital", "W04", 17.7900, 83.3480),
    ]
    records = [
        {
            "place_id": pid,
            "name": name,
            "place_type": ptype,
            "ward_id": wid,
            "latitude": lat,
            "longitude": lon,
        }
        for pid, name, ptype, wid, lat, lon in places
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "sensitive_places.json").write_text(
        json.dumps(records, indent=2), encoding="utf-8"
    )
    return records


if __name__ == "__main__":
    geo_dir = Path("data/geo")
    generate_wards(geo_dir)
    generate_sensitive_places(geo_dir)
    print("Generated wards.geojson and sensitive_places.json")
