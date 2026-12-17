from dataclasses import dataclass
from datetime import datetime

from .geometry import METERS_PER_MILE, haversine_miles
from .models_types import GeocodedLocation, RawRouteData
from .providers import BaseRoutingProvider


@dataclass(frozen=True)
class DemoCorridorScenario:
    id: str
    name: str
    origin: GeocodedLocation
    destination: GeocodedLocation
    description: str
    recommended_load_weight_lbs: float
    routes: list[RawRouteData]


def _polyline_length_meters(points: list[tuple[float, float]]) -> float:
    total_mi = sum(
        haversine_miles(points[i][0], points[i][1], points[i + 1][0], points[i + 1][1])
        for i in range(len(points) - 1)
    )
    return round(total_mi * 1.08 * METERS_PER_MILE, 1)


_CHICAGO_TO_DENVER_I80 = [
    (41.8781, -87.6298), (41.5250, -88.0817), (41.5236, -90.5776), (41.6611, -91.5302),
    (41.5868, -93.6250), (41.4047, -95.0139), (41.2565, -95.9345), (40.8136, -96.7026),
    (40.9264, -98.3420), (40.6994, -99.0817), (41.1239, -100.7654), (41.1069, -102.9760),
    (40.9583, -103.6580), (40.5853, -104.7000), (40.1672, -104.9800), (39.7392, -104.9903),
]

_CHICAGO_TO_DENVER_I70 = [
    (41.8781, -87.6298), (41.1200, -87.8612), (40.1164, -88.2434), (39.7817, -89.6501),
    (38.6270, -90.1994), (38.9517, -92.3341), (39.0997, -94.5786), (39.0473, -95.6752),
    (39.1836, -96.5717), (38.8403, -97.6114), (38.8792, -99.3268), (39.1225, -100.8546),
    (39.3428, -101.7102), (39.2633, -103.6920), (39.7294, -104.4500), (39.7392, -104.9903),
]

_CHICAGO_TO_DENVER_I90_WY = [
    (41.8781, -87.6298), (42.2711, -89.0940), (43.0731, -89.4012), (43.8014, -91.2396),
    (44.0121, -92.4802), (43.5446, -96.7311), (43.7094, -98.0298), (44.0805, -103.2310),
    (43.4799, -104.2000), (42.8666, -104.5000), (41.8555, -104.8200), (41.1400, -104.8202),
    (40.5853, -105.0844), (39.7392, -104.9903),
]

_SEATTLE_TO_SLC_I90_I84 = [
    (47.6062, -122.3321), (47.4235, -121.4126), (46.9965, -120.5478), (46.2396, -119.1006),
    (45.6721, -118.7886), (45.3243, -118.0877), (44.7749, -117.8344), (44.0266, -116.9629),
    (43.6150, -116.2023), (42.5629, -114.4609), (42.5480, -113.7600), (41.7370, -112.1650),
    (41.2230, -111.9738), (40.7608, -111.8910),
]

_SEATTLE_TO_SLC_I5_I84 = [
    (47.6062, -122.3321), (47.0379, -122.9007), (46.1382, -122.9382), (45.5152, -122.6784),
    (45.6015, -121.1787), (45.8400, -119.2900), (45.3243, -118.0877), (44.0266, -116.9629),
    (43.6150, -116.2023), (42.5629, -114.4609), (41.2230, -111.9738), (40.7608, -111.8910),
]

_SEATTLE_TO_SLC_NORTHERN = [
    (47.6062, -122.3321), (47.4235, -121.4126), (47.6588, -117.4260), (47.6777, -116.7805),
    (46.8721, -113.9940), (46.0038, -112.5348), (45.2200, -112.6300), (44.6600, -112.2200),
    (43.4917, -112.0339), (42.8713, -112.4455), (41.7370, -112.1650), (40.7608, -111.8910),
]

_MSP_TO_KC_I35 = [
    (44.9778, -93.2650), (44.0800, -93.2260), (43.1536, -93.2010), (42.0308, -93.6319),
    (41.5868, -93.6250), (40.7300, -93.7600), (39.7675, -94.0000), (39.0997, -94.5786),
]

_MSP_TO_KC_EAST_ALT = [
    (44.9778, -93.2650), (44.0121, -92.4802), (42.5006, -92.3426), (41.9779, -91.6656),
    (41.5868, -93.6250), (40.5000, -93.9000), (39.0997, -94.5786),
]

_FARGO_TO_BISMARCK_I94 = [
    (46.8772, -96.7898), (46.9222, -98.0000), (46.9061, -98.7084),
    (46.8780, -99.7800), (46.8083, -100.7837),
]

_FARGO_TO_BISMARCK_NORTH = [
    (46.8772, -96.7898), (47.4200, -97.6000), (47.4500, -99.1200),
    (47.2000, -100.2500), (46.8083, -100.7837),
]


def _demo_route(
    route_id: str,
    name: str,
    points: list[tuple[float, float]],
    duration_seconds: float,
    notices: list[str],
) -> RawRouteData:
    return RawRouteData(
        route_id=route_id,
        name=name,
        polyline_points=points,
        total_length_meters=_polyline_length_meters(points),
        total_duration_seconds=duration_seconds,
        notices=notices,
        provider_id="demo",
        supports_truck_profile=False,
        supports_weight_limits=False,
    )


DEMO_SCENARIOS: dict[str, DemoCorridorScenario] = {
    "chicago_denver": DemoCorridorScenario(
        id="chicago_denver",
        name="Chicago, IL -> Denver, CO (Plains Wind & Snowstorm)",
        origin=GeocodedLocation(
            query="Chicago, IL",
            label="Chicago, IL, USA",
            lat=41.8781,
            lng=-87.6298,
        ),
        destination=GeocodedLocation(
            query="Denver, CO",
            label="Denver, CO, USA",
            lat=39.7392,
            lng=-104.9903,
        ),
        description=(
            "3 corridor alternatives where early 45-54 mph plains winds trigger No-Travel on I-80 for "
            ">30,000 lb loads and Severe on >40,000 lb loads while I-70 stays safe; clears after +20h."
        ),
        recommended_load_weight_lbs=36000.0,
        routes=[
            _demo_route(
                "demo-chi-den-i80",
                "Route 1 (I-80 W via Omaha & Cheyenne)",
                _CHICAGO_TO_DENVER_I80,
                54600.0,
                ["Demo simulation corridor: High-wind I-80 Plains zone (not truck-restriction verified)."],
            ),
            _demo_route(
                "demo-chi-den-i70",
                "Route 2 (I-70 W via St. Louis & Kansas City)",
                _CHICAGO_TO_DENVER_I70,
                58500.0,
                ["Demo simulation corridor: Southern I-70 bypass (not truck-restriction verified)."],
            ),
            _demo_route(
                "demo-chi-den-i90",
                "Route 3 (I-90 W / I-29 S Northern Corridor)",
                _CHICAGO_TO_DENVER_I90_WY,
                63000.0,
                ["Demo simulation corridor: Northern snow-band zone (not truck-restriction verified)."],
            ),
        ],
    ),
    "seattle_salt_lake": DemoCorridorScenario(
        id="seattle_salt_lake",
        name="Seattle, WA -> Salt Lake City, UT (Cascade Pass Storm)",
        origin=GeocodedLocation(
            query="Seattle, WA",
            label="Seattle, WA, USA",
            lat=47.6062,
            lng=-122.3321,
        ),
        destination=GeocodedLocation(
            query="Salt Lake City, UT",
            label="Salt Lake City, UT, USA",
            lat=40.7608,
            lng=-111.8910,
        ),
        description=(
            "Compares Snoqualmie Pass (I-90), Columbia Gorge / I-84, and northern I-90/I-15 "
            "during a Cascade heavy snow and rain event."
        ),
        recommended_load_weight_lbs=42000.0,
        routes=[
            _demo_route(
                "demo-sea-slc-i90-i84",
                "Route 1 (I-90 E / I-82 / I-84 via Boise)",
                _SEATTLE_TO_SLC_I90_I84,
                47400.0,
                ["Demo simulation corridor: Snoqualmie Pass grade zone."],
            ),
            _demo_route(
                "demo-sea-slc-i5-i84",
                "Route 2 (I-5 S / I-84 E via Portland & Gorge)",
                _SEATTLE_TO_SLC_I5_I84,
                50400.0,
                ["Demo simulation corridor: Columbia River Gorge wind & rain corridor."],
            ),
            _demo_route(
                "demo-sea-slc-i15",
                "Route 3 (I-90 E / I-15 S via Missoula & Butte)",
                _SEATTLE_TO_SLC_NORTHERN,
                55800.0,
                ["Demo simulation corridor: Continental Divide snow zone."],
            ),
        ],
    ),
    "minneapolis_kansas_city": DemoCorridorScenario(
        id="minneapolis_kansas_city",
        name="Minneapolis, MN -> Kansas City, MO (2-Route Corridor)",
        origin=GeocodedLocation(
            query="Minneapolis, MN",
            label="Minneapolis, MN, USA",
            lat=44.9778,
            lng=-93.2650,
        ),
        destination=GeocodedLocation(
            query="Kansas City, MO",
            label="Kansas City, MO, USA",
            lat=39.0997,
            lng=-94.5786,
        ),
        description=(
            "2-route corridor (never fabricating a 3rd route) with heavy rain and high winds clearing after +12h."
        ),
        recommended_load_weight_lbs=24000.0,
        routes=[
            _demo_route(
                "demo-msp-kc-i35",
                "Route 1 (I-35 S Direct via Des Moines)",
                _MSP_TO_KC_I35,
                24300.0,
                ["Demo simulation corridor: Open prairie corridor."],
            ),
            _demo_route(
                "demo-msp-kc-east",
                "Route 2 (US-52 / I-380 / I-80 / I-35 Eastern Loop)",
                _MSP_TO_KC_EAST_ALT,
                27900.0,
                ["Demo simulation corridor: Eastern Iowa alternate."],
            ),
        ],
    ),
    "all_unsafe_blizzard": DemoCorridorScenario(
        id="all_unsafe_blizzard",
        name="Fargo, ND -> Bismarck, ND (All-Route No-Travel Blizzard)",
        origin=GeocodedLocation(
            query="Fargo, ND",
            label="Fargo, ND, USA",
            lat=46.8772,
            lng=-96.7898,
        ),
        destination=GeocodedLocation(
            query="Bismarck, ND",
            label="Bismarck, ND, USA",
            lat=46.8083,
            lng=-100.7837,
        ),
        description=(
            "Demonstrates zero safe routes available during hours +0..+12h (58 mph winds & >3.2 in/hr snow "
            "on all alternatives), clearing after +16h."
        ),
        recommended_load_weight_lbs=35000.0,
        routes=[
            _demo_route(
                "demo-far-bis-i94",
                "Route 1 (I-94 W Direct)",
                _FARGO_TO_BISMARCK_I94,
                11400.0,
                ["Demo simulation corridor: Extreme plains blizzard at +0h..+12h."],
            ),
            _demo_route(
                "demo-far-bis-north",
                "Route 2 (ND-200 W Northern Bypass)",
                _FARGO_TO_BISMARCK_NORTH,
                14400.0,
                ["Demo simulation corridor: Exposed rural highway blizzard at +0h..+12h."],
            ),
        ],
    ),
}


class DemoRoutingProvider(BaseRoutingProvider):
    """Clearly labeled simulated corridor provider for offline/unauthenticated demos."""

    provider_id = "demo"
    display_name = "Simulated Demo Corridors (No Truck Restrictions Verified)"
    supports_truck_profile = False
    supports_weight_limits = False

    def __init__(self, scenario_id: str = "chicago_denver") -> None:
        self.scenario = get_demo_scenario(scenario_id)

    def geocode(self, query: str) -> GeocodedLocation:
        if query.strip().lower() == self.scenario.destination.query.lower():
            return self.scenario.destination
        return self.scenario.origin

    def fetch_truck_routes(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        departure_utc: datetime,
        truck_load_weight_lbs: float,
    ) -> list[RawRouteData]:
        return list(self.scenario.routes[:3])


def list_demo_scenarios() -> list[DemoCorridorScenario]:
    return list(DEMO_SCENARIOS.values())


def get_demo_scenario(scenario_id: str) -> DemoCorridorScenario:
    if scenario_id in DEMO_SCENARIOS:
        return DEMO_SCENARIOS[scenario_id]
    raise KeyError(f"Unknown demo scenario '{scenario_id}'.")
