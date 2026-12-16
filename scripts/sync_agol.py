"""
Synchronizacja danych GIOŚ z ArcGIS Online przez czysty REST API (tylko requests).

Obsługuje dwie metody autoryzacji:
1. OAuth 2.0 Client Credentials (ARCGIS_CLIENT_ID + ARCGIS_CLIENT_SECRET) — działa nawet przy kontach SSO (AGH)!
2. Wbudowane konto ArcGIS Online (ARCGIS_USERNAME + ARCGIS_PASSWORD -> generateToken).

Cechy bezpieczeństwa i niezawodności:
- Nigdy nie czyści warstwy w AGOL, jeśli lista nowych rekordów jest pusta (ochrona przed awarią API GIOŚ).
- Automatycznie odczytuje schemat docelowej warstwy (?f=json): wykrywa, czy warstwa ma geometrię
  (Feature Layer vs Table) oraz czy pola dat są typu esriFieldTypeDate (epoch ms) czy String (ISO).
- Dla warstwy stacje_live: pełne odświeżenie (truncate lub fallback deleteFeatures -> addFeatures).
- Dla warstwy/tabeli pomiary_historia: przyrostowe dopisywanie (deduplikacja po record_key), dzięki czemu
  historia rośnie automatycznie każdego dnia bez duplikatów.
"""

from __future__ import annotations

import json
import os
from typing import Any

import requests

from gios_etl import GiosDataset

BATCH_SIZE = 200


class AgolClient:
    def __init__(self, portal_url: str, token: str) -> None:
        self.portal_url = portal_url.rstrip("/")
        self.token = token
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "AGH-Geoportale-GIOS-Sync/1.0"})

    @classmethod
    def from_env(cls) -> "AgolClient":
        portal_url = os.getenv("ARCGIS_PORTAL_URL", "https://agh-ust.maps.arcgis.com").strip().rstrip("/")
        direct_token = os.getenv("ARCGIS_TOKEN", "").strip()
        if direct_token:
            return cls(portal_url, direct_token)

        client_id = os.getenv("ARCGIS_CLIENT_ID", "").strip()
        client_secret = os.getenv("ARCGIS_CLIENT_SECRET", "").strip()
        if client_id and client_secret:
            token = cls._oauth_client_credentials(portal_url, client_id, client_secret)
            return cls(portal_url, token)

        username = os.getenv("ARCGIS_USERNAME", "").strip()
        password = os.getenv("ARCGIS_PASSWORD", "").strip()
        if username and password:
            token = cls._generate_token(portal_url, username, password)
            return cls(portal_url, token)

        raise ValueError(
            "Brak danych logowania ArcGIS Online! Ustaw w .env lub GitHub Secrets:\n"
            "  - ARCGIS_CLIENT_ID i ARCGIS_CLIENT_SECRET (OAuth 2.0, zalecane przy SSO AGH),\n"
            "  LUB\n"
            "  - ARCGIS_USERNAME i ARCGIS_PASSWORD (konto wbudowane ArcGIS)."
        )

    @staticmethod
    def _oauth_client_credentials(portal_url: str, client_id: str, client_secret: str) -> str:
        url = f"{portal_url}/sharing/rest/oauth2/token"
        resp = requests.post(
            url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "client_credentials",
                "expiration": 60,
                "f": "json",
            },
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
        if "access_token" not in data:
            raise RuntimeError(f"Błąd OAuth 2.0 ArcGIS Online: {data}")
        return str(data["access_token"])

    @staticmethod
    def _generate_token(portal_url: str, username: str, password: str) -> str:
        url = f"{portal_url}/sharing/rest/generateToken"
        resp = requests.post(
            url,
            data={
                "username": username,
                "password": password,
                "client": "referer",
                "referer": portal_url,
                "expiration": 60,
                "f": "json",
            },
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
        if "token" not in data:
            raise RuntimeError(
                f"Błąd generateToken ArcGIS Online: {data}. "
                "Jeśli konto AGH loguje się przez SSO, użyj OAuth 2.0 (ARCGIS_CLIENT_ID / ARCGIS_CLIENT_SECRET)."
            )
        return str(data["token"])

    def get_layer_metadata(self, layer_url: str) -> dict[str, Any]:
        url = layer_url.rstrip("/")
        resp = self.session.get(url, params={"f": "json", "token": self.token}, timeout=25)
        resp.raise_for_status()
        meta = resp.json()
        if "error" in meta:
            raise RuntimeError(f"Nie można odczytać metadanych warstwy {url}: {meta['error']}")
        return meta

    def clear_layer(self, layer_url: str) -> str:
        """Czyści warstwę przez /truncate, a gdy ta operacja jest wyłączona — przez /deleteFeatures."""
        base = layer_url.rstrip("/")
        trunc = self.session.post(
            f"{base}/truncate",
            data={"f": "json", "token": self.token},
            timeout=30,
        ).json()
        if "error" not in trunc and trunc.get("success", True):
            return "truncate"

        delete_res = self.session.post(
            f"{base}/deleteFeatures",
            data={"where": "1=1", "f": "json", "token": self.token},
            timeout=60,
        ).json()
        if "error" in delete_res:
            raise RuntimeError(f"Nie udało się wyczyścić warstwy {base}: {delete_res['error']}")
        return "deleteFeatures"

    def query_existing_values(self, layer_url: str, field_name: str) -> set[str]:
        """Pobiera wszystkie istniejące wartości wskazanego pola (np. record_key) z obsługą paginacji."""
        base = layer_url.rstrip("/")
        existing: set[str] = set()
        offset = 0
        page_size = 2000

        while True:
            resp = self.session.get(
                f"{base}/query",
                params={
                    "where": "1=1",
                    "outFields": field_name,
                    "returnGeometry": "false",
                    "resultOffset": offset,
                    "resultRecordCount": page_size,
                    "f": "json",
                    "token": self.token,
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise RuntimeError(f"Błąd zapytania query na {base}: {data['error']}")
            feats = data.get("features", [])
            for feat in feats:
                val = (feat.get("attributes") or {}).get(field_name)
                if val is not None:
                    existing.add(str(val))
            if not data.get("exceededTransferLimit") or len(feats) == 0:
                break
            offset += len(feats)
        return existing

    def add_features(self, layer_url: str, features: list[dict[str, Any]]) -> int:
        """Dodaje rekordy paczkami po BATCH_SIZE przez /addFeatures."""
        base = layer_url.rstrip("/")
        added_total = 0
        for start in range(0, len(features), BATCH_SIZE):
            chunk = features[start : start + BATCH_SIZE]
            resp = self.session.post(
                f"{base}/addFeatures",
                data={
                    "features": json.dumps(chunk, ensure_ascii=False),
                    "f": "json",
                    "token": self.token,
                },
                timeout=60,
            )
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise RuntimeError(f"Błąd addFeatures na {base}: {data['error']}")
            results = data.get("addResults", [])
            failed = [r for r in results if not r.get("success")]
            if failed:
                raise RuntimeError(f"Część rekordów nie zapisała się w {base}: {failed[:3]}")
            added_total += len(results)
        return added_total


def _build_features_for_layer(
    rows: list[dict[str, Any]],
    layer_meta: dict[str, Any],
) -> list[dict[str, Any]]:
    """Dopasowuje słowniki z ETL do dokładnego schematu pól i geometrii warstwy AGOL."""
    fields = layer_meta.get("fields", [])
    field_types: dict[str, str] = {}
    canonical_name: dict[str, str] = {}
    for f in fields:
        name = str(f["name"])
        ftype = str(f.get("type", ""))
        if ftype in ("esriFieldTypeOID", "esriFieldTypeGlobalID"):
            continue
        field_types[name] = ftype
        canonical_name[name.lower()] = name

    is_point_layer = (
        layer_meta.get("type") == "Feature Layer"
        and layer_meta.get("geometryType") == "esriGeometryPoint"
    )

    features: list[dict[str, Any]] = []
    for row in rows:
        attrs: dict[str, Any] = {}
        for key, value in row.items():
            if key.endswith("_ms"):
                continue
            target_field = canonical_name.get(key.lower())
            if not target_field:
                continue
            ftype = field_types[target_field]
            if ftype == "esriFieldTypeDate":
                ms_val = row.get(f"{key}_ms")
                attrs[target_field] = ms_val
            else:
                attrs[target_field] = value

        feat: dict[str, Any] = {"attributes": attrs}
        if is_point_layer and row.get("lon") is not None and row.get("lat") is not None:
            feat["geometry"] = {
                "x": float(row["lon"]),
                "y": float(row["lat"]),
                "spatialReference": {"wkid": 4326},
            }
        features.append(feat)
    return features


def sync_dataset_to_agol(
    dataset: GiosDataset,
    stations_layer_url: str,
    history_layer_url: str | None = None,
    rebuild_history: bool = False,
) -> dict[str, Any]:
    """Wykonuje kompletną synchronizację stacji (live) oraz historii pomiarów (incremental)."""
    if not dataset.stations_live:
        raise RuntimeError("Zbiór stacje_live jest pusty — przerywam, aby nie wyczyścić warstwy w AGOL.")

    client = AgolClient.from_env()
    summary: dict[str, Any] = {}

    # 1. Warstwa punktowa stacje_live (zawsze świeży snapshot wszystkich stacji)
    st_meta = client.get_layer_metadata(stations_layer_url)
    st_features = _build_features_for_layer(dataset.stations_live, st_meta)
    clear_mode = client.clear_layer(stations_layer_url)
    added_stations = client.add_features(stations_layer_url, st_features)
    summary["stations"] = {"clear_mode": clear_mode, "added": added_stations}

    # 2. Warstwa/tabela pomiary_historia (przyrostowy append z deduplikacją po record_key)
    if history_layer_url:
        hist_meta = client.get_layer_metadata(history_layer_url)
        if rebuild_history:
            hist_clear = client.clear_layer(history_layer_url)
            new_rows = dataset.history_rows
            skipped = 0
        else:
            hist_clear = "incremental"
            # Znajdź dokładną wielkość liter pola record_key w schemacie warstwy
            rec_key_field = next(
                (f["name"] for f in hist_meta.get("fields", []) if f["name"].lower() == "record_key"),
                "record_key",
            )
            existing_keys = client.query_existing_values(history_layer_url, rec_key_field)
            new_rows = [r for r in dataset.history_rows if r["record_key"] not in existing_keys]
            skipped = len(dataset.history_rows) - len(new_rows)

        hist_features = _build_features_for_layer(new_rows, hist_meta)
        added_hist = client.add_features(history_layer_url, hist_features) if hist_features else 0
        summary["history"] = {
            "mode": hist_clear,
            "added": added_hist,
            "skipped_duplicates": skipped,
        }

    return summary
