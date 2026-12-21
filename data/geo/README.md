# Geography Data (`data/geo`)

This directory contains:
- `wards.geojson`: 12 synthetic municipal ward polygons (`W01`–`W12`) centered around `17.704° N, 83.300° E`, covering Visakhapatnam and nearby areas such as Gajuwaka and Madhurawada.
- `sensitive_places.json`: 15 sensitive locations (schools, hospitals, fire stations) with coordinates and ward assignments.

## Replacing with Real Municipal Data
To use real city boundaries:
1. Replace `wards.geojson` with a GeoJSON `FeatureCollection` of `Polygon` or `MultiPolygon` features in EPSG:4326.
2. Ensure each feature's `properties` contains `ward_id` (string), `name` (string), and optional `population` (integer).
3. Re-run `make seed` to reload the `wards` table.
