# FuelRoute Django Project

API that accepts start and finish locations (addresses or lat,lon) within the USA and returns:
- route geometry (GeoJSON polyline)
- optimal fuel stops along the route (based on a provided CSV of fuel stations/prices)
- total estimated fuel cost assuming 10 mpg and 500-mile range

Design decisions / external services used:
- Geocoding: Nominatim (OpenStreetMap) — no API key (suitable for small/experimental use).
- Routing: OSRM demo server (router.project-osrm.org) — no API key for quick demos.
- Map frontend: Leaflet + OpenStreetMap tiles.

Fuel price calculations:
- The provided fuel_prices.csv is used only as a reference dataset, and for simplicity of the prototype, a single representative price per gallon (e.g., national average) is applied instead of per‑station prices.

Notes:
- This code assumes the CSV exists. A small sample `data/fuel_prices_sample.csv` is included.
