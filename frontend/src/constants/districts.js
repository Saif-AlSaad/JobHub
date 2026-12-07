// The 64 districts of Bangladesh, grouped by division.
// Names must match backend/app/services/location_service.py (BD_DISTRICTS);
// backend/tests/test_district_locations.py checks that both lists are identical.
export const DISTRICTS_BY_DIVISION = {
  Dhaka: ['Dhaka', 'Gazipur', 'Narayanganj', 'Narsingdi', 'Manikganj', 'Munshiganj', 'Tangail', 'Kishoreganj', 'Faridpur', 'Gopalganj', 'Madaripur', 'Rajbari', 'Shariatpur'],
  Chattogram: ['Chattogram', "Cox's Bazar", 'Cumilla', 'Brahmanbaria', 'Chandpur', 'Feni', 'Lakshmipur', 'Noakhali', 'Khagrachhari', 'Rangamati', 'Bandarban'],
  Rajshahi: ['Rajshahi', 'Bogura', 'Pabna', 'Sirajganj', 'Natore', 'Naogaon', 'Chapainawabganj', 'Joypurhat'],
  Khulna: ['Khulna', 'Jashore', 'Satkhira', 'Bagerhat', 'Kushtia', 'Jhenaidah', 'Magura', 'Narail', 'Chuadanga', 'Meherpur'],
  Barishal: ['Barishal', 'Patuakhali', 'Bhola', 'Pirojpur', 'Barguna', 'Jhalokathi'],
  Sylhet: ['Sylhet', 'Moulvibazar', 'Habiganj', 'Sunamganj'],
  Rangpur: ['Rangpur', 'Dinajpur', 'Kurigram', 'Gaibandha', 'Nilphamari', 'Lalmonirhat', 'Thakurgaon', 'Panchagarh'],
  Mymensingh: ['Mymensingh', 'Jamalpur', 'Netrokona', 'Sherpur'],
};

export const ALL_DISTRICTS = Object.values(DISTRICTS_BY_DIVISION).flat().sort((a, b) => a.localeCompare(b));

// Older district spellings.
const DISTRICT_ALIASES = {
  dacca: 'Dhaka', chittagong: 'Chattogram', ctg: 'Chattogram', comilla: 'Cumilla', bogra: 'Bogura', jessore: 'Jashore',
  barisal: 'Barishal', 'coxs bazar': "Cox's Bazar", 'cox bazar': "Cox's Bazar", 'chapai nawabganj': 'Chapainawabganj',
};

// Known areas, used only to pre-select a district.
const AREA_DISTRICTS = {
  savar: 'Dhaka', ashulia: 'Dhaka', 'daffodil smart city': 'Dhaka', uttara: 'Dhaka', mirpur: 'Dhaka', dhanmondi: 'Dhaka',
  banani: 'Dhaka', gulshan: 'Dhaka', mohakhali: 'Dhaka', 'kawran bazar': 'Dhaka', 'karwan bazar': 'Dhaka',
  motijheel: 'Dhaka', badda: 'Dhaka', bashundhara: 'Dhaka', tejgaon: 'Dhaka', mohammadpur: 'Dhaka',
  tongi: 'Gazipur', agrabad: 'Chattogram',
};

const normalize = (text) =>
  String(text || '').toLowerCase().replace(/['’]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();

/**
 * Best-guess district for free location text such as "Mirpur 10, Dhaka".
 * A district named in the text wins (the last one, as addresses end with the district);
 * otherwise a known area is used. Returns '' when nothing is recognised.
 */
const DISTRICT_KEYS = [
  ...ALL_DISTRICTS.map((name) => [normalize(name), name]),
  ...Object.entries(DISTRICT_ALIASES),
];

/** District explicitly named in the text (by name or older spelling); the last one wins. */
function namedDistrict(text) {
  const value = ` ${normalize(text)} `;
  let best = '';
  let bestPos = -1;
  for (const [key, name] of DISTRICT_KEYS) {
    const pos = value.lastIndexOf(` ${key} `);
    if (pos > bestPos) {
      bestPos = pos;
      best = name;
    }
  }
  return best;
}

export function guessDistrict(text) {
  if (!normalize(text)) return '';
  const named = namedDistrict(text);
  if (named) return named;
  const value = ` ${normalize(text)} `;
  for (const [area, district] of Object.entries(AREA_DISTRICTS)) {
    if (value.includes(` ${area} `)) return district;
  }
  return '';
}

/** Adds the district to an area text unless it already names it: "Mirpur 10" + "Dhaka" -> "Mirpur 10, Dhaka". */
export function withDistrict(areaText, district) {
  const area = String(areaText || '').trim();
  if (!district) return area;
  if (!area) return district;
  return namedDistrict(area) === district ? area : `${area}, ${district}`;
}
