import math
from typing import Dict, List

# Coordonnées approximatives par campus/quartier basées sur la brochure officielle EMSI (page 39).
EMSI_CAMPUSES: List[Dict] = [
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Maarif",
        "address": "217, bd Bir Anzarane, Casablanca",
        "phone": "0522 99 23 23",
        "email": "info.casa@emsi.ma",
        "lat": 33.5883,
        "lng": -7.6322,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Centre 1",
        "address": "105, rue Al Bakri, Casablanca",
        "phone": "0522 54 31 70",
        "email": "info.casa@emsi.ma",
        "lat": 33.5892,
        "lng": -7.6188,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Centre 2",
        "address": "135, rue Al Bakri, Casablanca",
        "phone": "0522 30 49 38",
        "email": "info.casa@emsi.ma",
        "lat": 33.5896,
        "lng": -7.6194,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Les Orangers",
        "address": "Lotissement Al Khawarismi, Casablanca",
        "phone": "0522 89 42 87",
        "email": "info.casa@emsi.ma",
        "lat": 33.5535,
        "lng": -7.6680,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Roudani",
        "address": "380, bd Brahim Roudani, Quartier Maarif, Casablanca",
        "phone": "0522 64 66 00",
        "email": "info.casa@emsi.ma",
        "lat": 33.5813,
        "lng": -7.6336,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casablanca Moulay Youssef",
        "address": "7, Abou Youssef El Kindy, Casablanca",
        "phone": "0522 64 65 66",
        "email": "info.casa@emsi.ma",
        "lat": 33.5912,
        "lng": -7.6245,
    },
    {
        "city": "Casablanca",
        "name": "EMSI Casa Anfa",
        "address": "Angle Bd de l'Aéropostale et Bd Oued Oum Rabia, Casablanca",
        "phone": "06 66 88 35 38",
        "email": "info.casa@emsi.ma",
        "lat": 33.5682,
        "lng": -7.6625,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Agdal 1",
        "address": "Imm 52, Av. Omar Ben Khattab, Agdal, Rabat",
        "phone": "0537 77 72 77",
        "email": "info.rabat@emsi.ma",
        "lat": 33.9917,
        "lng": -6.8583,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Agdal 2",
        "address": "Angle Oqbah, Agdal, Rabat",
        "phone": "0537 77 74 77",
        "email": "info.rabat@emsi.ma",
        "lat": 33.9965,
        "lng": -6.8510,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Souissi",
        "address": "Angle rues Zerhoun, Ejoukak & Ait Brahim, Souissi, Rabat",
        "phone": "0537 75 57 58",
        "email": "info.rabat@emsi.ma",
        "lat": 33.9868,
        "lng": -6.8270,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Centre 1",
        "address": "49, rue Patrice Lumumba, Rabat",
        "phone": "0537 76 40 50",
        "email": "info.rabat@emsi.ma",
        "lat": 34.0170,
        "lng": -6.8330,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Centre 2",
        "address": "Rue Moulay Abdalhafid, Hassan, Rabat",
        "phone": "0537 66 10 20",
        "email": "info.rabat@emsi.ma",
        "lat": 34.0205,
        "lng": -6.8302,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Bouregreg",
        "address": "13 bis, rue Abdelmoumen, Rabat",
        "phone": "0537 26 36 36",
        "email": "info.rabat@emsi.ma",
        "lat": 34.0228,
        "lng": -6.8255,
    },
    {
        "city": "Rabat",
        "name": "EMSI Rabat Hassan",
        "address": "Angle Av. Abou Inane et rue Haj Mohamed Rifai, Rabat",
        "phone": "0537 66 58 58",
        "email": "info.rabat@emsi.ma",
        "lat": 34.0190,
        "lng": -6.8290,
    },
    {
        "city": "Marrakech",
        "name": "EMSI Marrakech Centre",
        "address": "05, Lot Bouizgaren, Route de Safi, Marrakech",
        "phone": "0524 42 22 22",
        "email": "info.marrakech@emsi.ma",
        "lat": 31.6533,
        "lng": -8.0211,
    },
    {
        "city": "Marrakech",
        "name": "EMSI Marrakech Guéliz",
        "address": "Angle Av. Hassan II et rue Yougoslavie, Guéliz, Marrakech",
        "phone": "0524 42 36 73",
        "email": "info.marrakech@emsi.ma",
        "lat": 31.6340,
        "lng": -8.0120,
    },
    {
        "city": "Tanger",
        "name": "EMSI Tanger",
        "address": "Angle rue Omar Ibn Abdelaziz & rue Sejelmassa, Tanger",
        "phone": "0539 94 03 08",
        "email": "info.tanger@emsi.ma",
        "lat": 35.7639,
        "lng": -5.8056,
    },
    {
        "city": "Fès",
        "name": "EMSI Fès",
        "address": "5, Av. Lalla Aicha, Champs de Course, Fès",
        "phone": "0535 97 55 55",
        "email": "info.fes@emsi.ma",
        "lat": 34.0417,
        "lng": -5.0042,
    },
]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def find_nearest_campuses(lat: float, lng: float, limit: int = 3) -> List[Dict]:
    ranked = []
    for campus in EMSI_CAMPUSES:
        dist = haversine_km(lat, lng, campus["lat"], campus["lng"])
        ranked.append({**campus, "distance_km": round(dist, 2)})
    ranked.sort(key=lambda item: item["distance_km"])
    return ranked[:limit]
