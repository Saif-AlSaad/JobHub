import math
import re
from typing import Dict, Tuple, Optional, List, Iterable

# Bangladesh Tech Hub & University Coordinate Registry
LOCATION_COORDINATES: Dict[str, Tuple[float, float]] = {
    "dhaka": (23.8103, 90.4125),
    "savar": (23.8560, 90.2600),
    "daffodil smart city": (23.8767, 90.3204),
    "uttara": (23.8759, 90.3795),
    "mirpur": (23.8071, 90.3686),
    "dhanmondi": (23.7461, 90.3742),
    "banani": (23.7937, 90.4043),
    "gulshan": (23.7925, 90.4178),
    "mohakhali": (23.7776, 90.4005),
    "kawran bazar": (23.7516, 90.3944),
    "motijheel": (23.7330, 90.4172),
    "badda": (23.7806, 90.4267),
    "bashundhara": (23.8191, 90.4357),
    "chattogram": (22.3569, 91.7832),
    "sylhet": (24.8949, 91.8687),
    "rajshahi": (24.3745, 88.6042),
}

def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great circle distance between two points 
    on the earth (specified in decimal degrees) in kilometers.
    """
    R = 6371.0 # Radius of the earth in km

    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (math.sin(d_lat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(d_lon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distance = R * c
    return round(distance, 2)

def get_coordinates_for_location(location_name: str) -> Tuple[float, float]:
    """Retrieve approximate lat, lon for recognized city / area names."""
    if not location_name:
        return LOCATION_COORDINATES["dhaka"]
    
    loc_clean = location_name.lower().strip()
    for key, coords in LOCATION_COORDINATES.items():
        if key in loc_clean:
            return coords
    return LOCATION_COORDINATES["dhaka"]

def calculate_location_fit(
    seeker_lat: Optional[float],
    seeker_lon: Optional[float],
    job_lat: Optional[float],
    job_lon: Optional[float],
    is_remote: bool = False,
    alert_radius_km: float = 10.0
) -> Dict[str, any]:
    """
    Evaluates geographic suitability between candidate preference and job opportunity.
    Returns:
    - distance_km
    - is_nearby (within user configured alert radius)
    - score (0 to 100)
    - note (e.g. '3.4 km from your preferred location' or 'Remote Opportunity')
    """
    if is_remote:
        return {
            "distance_km": 0.0,
            "is_nearby": True,
            "score": 100.0,
            "note": "Remote opportunity (Accessible from anywhere)"
        }
    
    if seeker_lat is None or seeker_lon is None or job_lat is None or job_lon is None:
        return {
            "distance_km": None,
            "is_nearby": True,
            "score": 75.0,
            "note": "Location matching pending specific coordinates"
        }
    
    distance = haversine_distance(seeker_lat, seeker_lon, job_lat, job_lon)
    safe_radius = max(0.1, float(alert_radius_km) if alert_radius_km is not None else 10.0)
    is_nearby = distance <= safe_radius

    # Proximity grading
    if distance <= 2.0:
        score = 100.0
    elif distance <= safe_radius:
        # Scale smoothly between 100 and 80
        score = 100.0 - ((distance / safe_radius) * 20.0)
    elif distance <= (safe_radius * 2):
        score = 65.0
    else:
        score = 40.0

    return {
        "distance_km": distance,
        "is_nearby": is_nearby,
        "score": round(score, 1),
        "note": f"{distance} km from your preferred location"
    }


# ---------------------------------------------------------------------------
# Bangladesh district registry (used by district-based job alerts)
# ---------------------------------------------------------------------------

# All 64 districts of Bangladesh with approximate district headquarters coordinates.
BD_DISTRICTS: Dict[str, Tuple[float, float]] = {
    # Dhaka Division
    "Dhaka": (23.8103, 90.4125),
    "Gazipur": (23.9999, 90.4203),
    "Narayanganj": (23.6238, 90.5000),
    "Narsingdi": (23.9322, 90.7151),
    "Manikganj": (23.8617, 90.0003),
    "Munshiganj": (23.5422, 90.5305),
    "Tangail": (24.2513, 89.9167),
    "Kishoreganj": (24.4449, 90.7766),
    "Faridpur": (23.6070, 89.8429),
    "Gopalganj": (23.0050, 89.8266),
    "Madaripur": (23.1641, 90.1896),
    "Rajbari": (23.7574, 89.6445),
    "Shariatpur": (23.2423, 90.4348),
    # Chattogram Division
    "Chattogram": (22.3569, 91.7832),
    "Cox's Bazar": (21.4272, 92.0058),
    "Cumilla": (23.4607, 91.1809),
    "Brahmanbaria": (23.9571, 91.1119),
    "Chandpur": (23.2333, 90.6713),
    "Feni": (23.0159, 91.3976),
    "Lakshmipur": (22.9447, 90.8282),
    "Noakhali": (22.8696, 91.0995),
    "Khagrachhari": (23.1193, 91.9847),
    "Rangamati": (22.6574, 92.1733),
    "Bandarban": (22.1953, 92.2184),
    # Rajshahi Division
    "Rajshahi": (24.3745, 88.6042),
    "Bogura": (24.8465, 89.3773),
    "Pabna": (24.0064, 89.2372),
    "Sirajganj": (24.4534, 89.7007),
    "Natore": (24.4206, 89.0000),
    "Naogaon": (24.7936, 88.9318),
    "Chapainawabganj": (24.5965, 88.2776),
    "Joypurhat": (25.0968, 89.0227),
    # Khulna Division
    "Khulna": (22.8456, 89.5403),
    "Jashore": (23.1664, 89.2081),
    "Satkhira": (22.7185, 89.0705),
    "Bagerhat": (22.6516, 89.7859),
    "Kushtia": (23.9013, 89.1205),
    "Jhenaidah": (23.5450, 89.1726),
    "Magura": (23.4873, 89.4199),
    "Narail": (23.1725, 89.5126),
    "Chuadanga": (23.6402, 88.8418),
    "Meherpur": (23.7622, 88.6318),
    # Barishal Division
    "Barishal": (22.7010, 90.3535),
    "Patuakhali": (22.3596, 90.3299),
    "Bhola": (22.6859, 90.6482),
    "Pirojpur": (22.5841, 89.9720),
    "Barguna": (22.0953, 90.1121),
    "Jhalokathi": (22.6406, 90.1987),
    # Sylhet Division
    "Sylhet": (24.8949, 91.8687),
    "Moulvibazar": (24.4829, 91.7774),
    "Habiganj": (24.3745, 91.4155),
    "Sunamganj": (25.0715, 91.3992),
    # Rangpur Division
    "Rangpur": (25.7439, 89.2752),
    "Dinajpur": (25.6217, 88.6354),
    "Kurigram": (25.8054, 89.6362),
    "Gaibandha": (25.3288, 89.5280),
    "Nilphamari": (25.9310, 88.8560),
    "Lalmonirhat": (25.9923, 89.2847),
    "Thakurgaon": (26.0337, 88.4617),
    "Panchagarh": (26.3411, 88.5542),
    # Mymensingh Division
    "Mymensingh": (24.7471, 90.4203),
    "Jamalpur": (24.9375, 89.9378),
    "Netrokona": (24.8709, 90.7279),
    "Sherpur": (25.0205, 90.0153),
}

# Older / alternative spellings -> canonical district name.
DISTRICT_ALIASES: Dict[str, str] = {
    "dacca": "Dhaka",
    "chittagong": "Chattogram",
    "ctg": "Chattogram",
    "comilla": "Cumilla",
    "coxs bazar": "Cox's Bazar",
    "cox bazar": "Cox's Bazar",
    "coxsbazar": "Cox's Bazar",
    "bogra": "Bogura",
    "jessore": "Jashore",
    "barisal": "Barishal",
    "chapai nawabganj": "Chapainawabganj",
    "chapai": "Chapainawabganj",
    "jhalakati": "Jhalokathi",
    "jhalokati": "Jhalokathi",
    "jhalakathi": "Jhalokathi",
    "maulvibazar": "Moulvibazar",
    "moulvi bazar": "Moulvibazar",
    "hobiganj": "Habiganj",
    "netrakona": "Netrokona",
    "khagrachari": "Khagrachhari",
    "laxmipur": "Lakshmipur",
    "lakhsmipur": "Lakshmipur",
    "kishorganj": "Kishoreganj",
    "brahmmanbaria": "Brahmanbaria",
    "b baria": "Brahmanbaria",
    "jhenaidaha": "Jhenaidah",
    "jashore sadar": "Jashore",
}

# Known areas / neighbourhoods: (latitude, longitude, district).
AREA_LOCATIONS: Dict[str, Tuple[float, float, str]] = {
    "daffodil smart city": (23.8767, 90.3204, "Dhaka"),
    "savar": (23.8560, 90.2600, "Dhaka"),
    "ashulia": (23.9000, 90.3300, "Dhaka"),
    "uttara": (23.8759, 90.3795, "Dhaka"),
    "mirpur": (23.8071, 90.3686, "Dhaka"),
    "dhanmondi": (23.7461, 90.3742, "Dhaka"),
    "banani": (23.7937, 90.4043, "Dhaka"),
    "gulshan": (23.7925, 90.4178, "Dhaka"),
    "mohakhali": (23.7776, 90.4005, "Dhaka"),
    "kawran bazar": (23.7516, 90.3944, "Dhaka"),
    "karwan bazar": (23.7516, 90.3944, "Dhaka"),
    "motijheel": (23.7330, 90.4172, "Dhaka"),
    "badda": (23.7806, 90.4267, "Dhaka"),
    "bashundhara": (23.8191, 90.4357, "Dhaka"),
    "tejgaon": (23.7639, 90.3925, "Dhaka"),
    "mohammadpur": (23.7662, 90.3589, "Dhaka"),
    "tongi": (23.8915, 90.4023, "Gazipur"),
    "agrabad": (22.3247, 91.8123, "Chattogram"),
}


def _normalize_text(value: str) -> str:
    """Lowercase, drop apostrophes, turn other punctuation into spaces, collapse spaces."""
    text = (value or "").lower().replace("'", "").replace("’", "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# Lookup of every normalized district name and alias -> canonical name.
_DISTRICT_LOOKUP: Dict[str, str] = {_normalize_text(name): name for name in BD_DISTRICTS}
_DISTRICT_LOOKUP.update({_normalize_text(alias): name for alias, name in DISTRICT_ALIASES.items()})

# Longest keys first so multi-word names win over shorter ones.
_DISTRICT_KEYS_BY_LENGTH = sorted(_DISTRICT_LOOKUP, key=len, reverse=True)
_AREA_KEYS_BY_LENGTH = sorted(AREA_LOCATIONS, key=len, reverse=True)


def _find_key(text: str, key: str) -> int:
    """Position of the last whole-word occurrence of `key` inside normalized `text`, or -1."""
    last = -1
    for match in re.finditer(rf"\b{re.escape(key)}\b", text):
        last = match.start()
    return last


def list_districts() -> List[str]:
    """All 64 canonical district names, alphabetically."""
    return sorted(BD_DISTRICTS)


def normalize_district(name: Optional[str]) -> Optional[str]:
    """
    Returns the canonical district name for an exact district name or alias
    (case and punctuation insensitive), or None if it is not a known district.
    """
    if not name:
        return None
    return _DISTRICT_LOOKUP.get(_normalize_text(name))


def normalize_district_list(names: Optional[Iterable[str]]) -> Tuple[List[str], List[str]]:
    """
    Normalizes a list of district names.
    Returns (valid canonical districts without duplicates, unrecognized inputs).
    """
    valid: List[str] = []
    invalid: List[str] = []
    for raw in names or []:
        canonical = normalize_district(raw)
        if canonical is None:
            invalid.append(raw)
        elif canonical not in valid:
            valid.append(canonical)
    return valid, invalid


def detect_district(location_text: Optional[str]) -> Optional[str]:
    """
    Works out the district from free-form location text such as "Mirpur 10, Dhaka"
    or "Agrabad, Chittagong". A district name written in the text wins (the last one,
    since addresses end with the district, e.g. "Sherpur, Bogura"); otherwise a known
    area name is used. Returns None when nothing is recognised.
    """
    text = _normalize_text(location_text or "")
    if not text:
        return None

    # 1. Explicit district names / aliases: the last one in the text wins.
    best_pos, best_district = None, None
    for key in _DISTRICT_KEYS_BY_LENGTH:
        pos = _find_key(text, key)
        if pos >= 0 and (best_pos is None or pos > best_pos):
            best_pos, best_district = pos, _DISTRICT_LOOKUP[key]
    if best_district:
        return best_district

    # 2. Known areas.
    for area in _AREA_KEYS_BY_LENGTH:
        if _find_key(text, area) >= 0:
            return AREA_LOCATIONS[area][2]
    return None


def get_district_coordinates(district: Optional[str]) -> Optional[Tuple[float, float]]:
    """Headquarters coordinates of a district (name or alias), or None."""
    canonical = normalize_district(district)
    return BD_DISTRICTS.get(canonical) if canonical else None


def resolve_office_coordinates(location_text: Optional[str], district: Optional[str] = None) -> Tuple[float, float]:
    """
    Best available office coordinates for a job:
      1. A known area in the location text (only if it lies in the given district, when one is given)
      2. The district headquarters (given district, else the one detected from the text)
      3. The legacy lookup (falls back to central Dhaka)
    """
    text = _normalize_text(location_text or "")
    canonical = normalize_district(district) if district else None

    for area in _AREA_KEYS_BY_LENGTH:
        if _find_key(text, area) >= 0:
            lat, lon, area_district = AREA_LOCATIONS[area]
            if canonical is None or area_district == canonical:
                return (lat, lon)
            break

    district_coords = get_district_coordinates(canonical or detect_district(location_text))
    if district_coords:
        return district_coords

    return get_coordinates_for_location(location_text or "")
