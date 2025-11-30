import math
import requests
import shelve
import hashlib
import json
from pathlib import Path
import numpy as np
from django.http import JsonResponse, HttpResponseBadRequest
from django.views.decorators.http import require_GET
from django.conf import settings
from pyproj import Geod

BASE_DIR = settings.BASE_DIR
G = Geod(ellps='WGS84')

DATA_PATH = BASE_DIR / 'data'
CACHE_PATH = DATA_PATH / 'cache.db'

# ---------- CONFIG: change this to whatever price per gallon you want ----------
DEFAULT_PRICE_PER_GALLON = 3.50  # USD per gallon (editable)

# ----------------- cache helpers -----------------

def cache_get(key):
    try:
        with shelve.open(str(CACHE_PATH)) as db:
            return db.get(key)
    except Exception:
        return None

def cache_set(key, value):
    try:
        with shelve.open(str(CACHE_PATH)) as db:
            db[key] = value
    except Exception:
        pass

def make_key(prefix, *parts):
    h = hashlib.sha1(('|'.join(map(str, parts))).encode('utf-8')).hexdigest()
    return f"{prefix}:{h}"

# ----------------- geocoding & routing -----------------

def geocode(location):
    # accept "lat,lon"
    if isinstance(location, (list, tuple)) and len(location) == 2:
        return float(location[0]), float(location[1])
    if ',' in location:
        try:
            lat, lon = [float(x.strip()) for x in location.split(',')]
            return lat, lon
        except:
            pass

    key = make_key('geocode', location)
    cached = cache_get(key)
    if cached:
        return cached

    url = 'https://nominatim.openstreetmap.org/search'
    params = {
        'q': location,
        'format': 'json',
        'limit': 1,
        'countrycodes': 'us'
    }
    r = requests.get(
        url,
        params=params,
        headers={'User-Agent': 'fuelroute-demo/1.0'},
        timeout=10
    )
    r.raise_for_status()
    j = r.json()
    if not j:
        raise ValueError('geocode: no result')
    latlon = (float(j[0]['lat']), float(j[0]['lon']))
    cache_set(key, latlon)
    return latlon

def osrm_route(start, end):
    key = make_key('route', start, end)
    cached = cache_get(key)
    if cached:
        return cached['geom'], cached['distance_m']

    coords = f"{start[1]},{start[0]};{end[1]},{end[0]}"
    url = f'https://router.project-osrm.org/route/v1/car/{coords}'
    params = {'overview': 'full', 'geometries': 'geojson'}
    r = requests.get(url, params=params, timeout=20)
    r.raise_for_status()
    j = r.json()
    if 'routes' not in j or not j['routes']:
        raise ValueError('route: no route')
    route = j['routes'][0]
    geom = route['geometry']
    distance_m = route['distance']
    cache_set(key, {'geom': geom, 'distance_m': distance_m})
    return geom, distance_m

# ----------------- main API -----------------

@require_GET
def route_api(request):
    start = request.GET.get('start')
    end = request.GET.get('end')

    # Optional overrides
    try:
        MPG = float(request.GET.get('mpg', '10'))
        RANGE_MILES = float(request.GET.get('range', '500'))
    except:
        MPG = 10.0
        RANGE_MILES = 500.0

    if not start or not end:
        return HttpResponseBadRequest('Provide start and end as address or "lat,lon"')

    # Geocode
    try:
        s_lat, s_lon = geocode(start)
        e_lat, e_lon = geocode(end)
    except Exception as e:
        return HttpResponseBadRequest(f'Geocoding failed: {e}')

    # Route
    try:
        geom, distance_m = osrm_route((s_lat, s_lon), (e_lat, e_lon))
    except Exception as e:
        return HttpResponseBadRequest(f'Routing failed: {e}')

    coords = geom.get('coordinates', [])  # [ [lon,lat], ... ]
    if not coords:
        return HttpResponseBadRequest('No route geometry returned')

    # cumulative distances in meters along route
    cumd = [0.0]
    total = 0.0
    for i in range(1, len(coords)):
        lon1, lat1 = coords[i - 1]
        lon2, lat2 = coords[i]
        seg = abs(G.inv(lon1, lat1, lon2, lat2)[2])
        total += seg
        cumd.append(total)
    total_miles = distance_m / 1609.344

    # Determine refuel mile markers (miles from start)
    refuel_miles = []
    miles_needed = RANGE_MILES
    while miles_needed < total_miles - 1e-6:
        refuel_miles.append(miles_needed)
        miles_needed += RANGE_MILES

    # Map refuel miles to coordinates (for UI only)
    refuel_points = []
    for rm in refuel_miles:
        target_m = rm * 1609.344
        idx = next((i for i, d in enumerate(cumd) if d >= target_m), len(cumd) - 1)
        idx = max(0, idx - 1)
        lon, lat = coords[idx]
        refuel_points.append((lat, lon, rm))

    # ----------------- SIMPLE COST CALCULATION -----------------
    # Total gallons needed for whole trip
    total_gallons = total_miles / MPG
    total_cost = round(total_gallons * DEFAULT_PRICE_PER_GALLON, 2)

    # For front‑end display, make "virtual" fuel stops at each refuel point
    fuel_stops = []
    last_mile = 0.0
    for plat, plon, rmiles in refuel_points:
        miles_segment = rmiles - last_mile
        gallons_segment = miles_segment / MPG
        cost_segment = round(gallons_segment * DEFAULT_PRICE_PER_GALLON, 2)
        last_mile = rmiles
        fuel_stops.append({
            'station': {
                'name': f'Virtual stop at {rmiles:.1f} mi',
                'lat': plat,
                'lon': plon,
                'price': DEFAULT_PRICE_PER_GALLON
            },
            'at_mile': rmiles,
            'gallons': round(gallons_segment, 2),
            'cost': cost_segment
        })

    # Last segment (from last stop to end)
    if refuel_miles:
        remaining_miles = max(total_miles - refuel_miles[-1], 0)
    else:
        remaining_miles = total_miles
    remaining_gallons = remaining_miles / MPG
    # not added as an extra stop; cost is already in total_cost

    response = {
        'distance_meters': distance_m,
        'distance_miles': round(total_miles, 2),
        'geometry': geom,
        'fuel_stops': fuel_stops,
        'estimated_total_fuel_cost_usd': total_cost,
        'assumptions': {
            'mpg': MPG,
            'range_miles': RANGE_MILES,
            'price_per_gallon_usd': DEFAULT_PRICE_PER_GALLON
        }
    }
    return JsonResponse(response)

@require_GET
def sample_stations(request):
    # Kept only for compatibility; no stations are used now.
    return JsonResponse({'info': 'This simplified version uses a fixed price per gallon, not station data.'})

