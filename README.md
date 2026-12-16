# Geoportale AGH — Dashboard Jakości Powietrza GIOŚ (Live Auto-Sync)

Automatyczny pipeline ETL + synchronizacja z **ArcGIS Online** dla projektu zaliczeniowego (Ćwiczenia 9 — wariant „na żywo” na zwolnienie z kolokwium na 5.0).

## Architektura rozwiązania

```
API GIOŚ v1 (JSON-LD)
  ├── /station/findAll         (stacje w Małopolsce)
  ├── /station/sensors/{id}    (wykrycie aktywnych sensorów 1h, pominięcie manualnych)
  ├── /data/getData/{sensorId} (pomiary 1h -> średnie kroczące 24h dla PM10, PM2.5, NO2)
  └── /aqindex/getIndex/{id}   (Polski Indeks Jakości Powietrza)
          │
          ▼  [GitHub Actions: cron co 3h, bez ingerencji człowieka, 0 kredytów za Notebooki]
scripts/run_pipeline.py
  ├── scripts/gios_etl.py      -> stacje_live (6 stacji) + pomiary_historia (szereg czasowy)
  └── scripts/sync_agol.py     -> ArcGIS Online REST API (truncate+addFeatures / przyrostowy append)
          │
          ▼
ArcGIS Online (organizacja AGH-UST)
  ├── Hosted Feature Layer: stacje_live       (mapa, wskaźniki, lista)
  ├── Hosted Feature Layer: pomiary_historia  (wykresy czasowe 24h/1h)
  ├── (Opcjonalnie) Publiczne Read-Only Views (dobra praktyka z Zajęć 10!)
  ├── Web Map (symbolizacja + Pop-up w Arcade)
  └── ArcGIS Dashboard (wskaźniki, lista z wyszukiwaniem, wykresy z linią normy, filtry)
```

---

## Wdrożenie krok po kroku (ok. 15–20 minut)

### Krok 0: Grupa edycyjna w AGOL (wykonuje prowadząca)
Poproś prowadzącą o utworzenie **grupy z uprawnieniem współedycji (Shared Update Group)** w `agh-ust.maps.arcgis.com` dla Waszej 3–4 osobowej grupy. Wszystkie poniższe elementy udostępnij tej grupie.

### Krok 1: Pierwsze wgranie 2 warstw do ArcGIS Online (z wygenerowanych CSV)
Pliki `data/stacje_live.csv` oraz `data/pomiary_historia.csv` są już wygenerowane (lub odświeżysz je poleceniem `python scripts/run_pipeline.py --local-only`).

1. W ArcGIS Online → **Content → New item → Your device** → wybierz `data/stacje_live.csv`:
   - Wybierz **Add and create a hosted feature layer**.
   - Sprawdź, że `lon` i `lat` zostały rozpoznane jako współrzędne (Longitude / Latitude).
   - Upewnij się, że `measured_at` i `updated_at` mają typ **Date** (a `pm10_24h`, `pm25_24h`, `no2_24h` typ **Double**).
   - Zapisz jako np. `GIOS_Malopolska_Stacje_Live`.
   - W ustawieniach warstwy (**Settings**) włącz **Enable editing** (wymagane dla REST `addFeatures`/`deleteFeatures` dla konta grupy).
   - Skopiuj adres **URL** z zakładki **Overview** (na dole po prawej) i dopisz `/0` na końcu, np.:
     `https://services.arcgis.com/.../arcgis/rest/services/GIOS_Malopolska_Stacje_Live/FeatureServer/0`
2. Powtórz dokładnie to samo dla `data/pomiary_historia.csv`:
   - Zapisz jako `GIOS_Malopolska_Pomiary_Historia`.
   - Możesz dodać jako Hosted Table (bez geometrii — oszczędza kredyty!) lub Feature Layer — `sync_agol.py` automatycznie wykrywa typ!
   - Włącz **Enable editing** i skopiuj URL kończący się na `/FeatureServer/0`.
3. *(Bonus z Zajęć 10 — bezpieczeństwo!)* Na obu warstwach kliknij **Create View Layer**, wyłącz edycję na widokach i to **widoki** podepnij do publicznego Dashboardu!

### Krok 2: Skonfiguruj automatyczne odświeżanie (GitHub Actions)
1. Utwórz nowe repozytorium na GitHubie (może być **prywatne** lub publiczne) i wypchnij zawartość folderu `02_projekty/geoportale-gios-live/`.
2. Wejdź w **Settings → Secrets and variables → Actions → New repository secret** i dodaj:
   - `ARCGIS_PORTAL_URL`: `https://agh-ust.maps.arcgis.com`
   - `AGOL_STATIONS_LAYER_URL`: URL warstwy `stacje_live` (`.../FeatureServer/0`)
   - `AGOL_HISTORY_LAYER_URL`: URL warstwy `pomiary_historia` (`.../FeatureServer/0`)
   - **Dane logowania** (wybierz JEDNĄ opcję):
     - **Opcja A (konto wbudowane ArcGIS):** `ARCGIS_USERNAME` oraz `ARCGIS_PASSWORD`.
     - **Opcja B (jeśli AGH wymaga SSO — działa zawsze!):** w ArcGIS Online wejdź w **Content → New item → Developer credentials → OAuth 2.0**, skopiuj `Client ID` i `Client Secret` i zapisz jako `ARCGIS_CLIENT_ID` oraz `ARCGIS_CLIENT_SECRET`.
3. Wejdź w zakładkę **Actions → Aktualizacja danych GIOŚ w ArcGIS Online → Run workflow** i sprawdź zielony ptaszek! Od tego momentu dane aktualizują się automatycznie **co 3 godziny** bez żadnej ingerencji człowieka.

### Krok 3: Web Map (5 minut)
1. W ArcGIS Online otwórz **Map Viewer**, dodaj warstwę `GIOS_Malopolska_Stacje_Live` (oraz `GIOS_Malopolska_Pomiary_Historia` jako tabelę/warstwę pomocniczą).
2. Wybierz stonowaną mapę bazową (**Dark Gray Canvas** dla ciemnego dashboardu lub **Light Gray Canvas**).
3. Wklej gotowy skrypt symbolizacji oraz Pop-up z pliku `arcade/arcade_wyrazenia.md`.
4. Włącz **Refresh Interval** na warstwie (np. co 15 min) — dzięki temu otwarty Dashboard sam się odświeża!
5. Zapisz mapę jako `Mapa_GIOS_Malopolska_Live`.

### Krok 4: ArcGIS Dashboard (10 minut)
1. Otwórz **Dashboards → Create Dashboard**, dodaj zapisaną mapę `Mapa_GIOS_Malopolska_Live`.
2. Dodaj wymagane i wyróżniające elementy:
   - **3 Wskaźniki (Indicators):** średnia 24h **PM10**, **PM2.5**, **NO₂** z formatowaniem warunkowym Arcade (`arcade/arcade_wyrazenia.md` sekcja 3).
   - **1 Lista stacji (List):** warstwa `stacje_live`, sortowanie malejąco po `pm10_24h`, **włącz Search**, wklej kod Arcade + HTML z sekcji 4.
   - **1 Wykres (Serial Chart):** warstwa `pomiary_historia`, kategoria = `measured_at` (Date), seria = `pm10_24h` (drugi wykres lub zakładka w tym samym panelu dla `pm25_24h` i `no2_24h`), dodaj **Guide** (przerywaną czerwoną linię normy: `50` dla PM10, `15` dla PM2.5, `25` dla NO₂!).
   - **Nagłówek (Header):** tytuł + **Category Selector** (wybór stacji / miasta) + **Date Selector** (np. ostatnie 24h / 7 dni / cały okres).
3. Skonfiguruj **Actions (Interaktywność)**:
   - Kliknięcie stacji na **Liście** → *Filter* wykresy i wskaźniki (po `station_id`) + *Zoom/Flash* na Mapie!
   - Kliknięcie stacji na **Mapie** → *Filter* wykresy i wskaźniki (po `station_id`).
   - Zmiana zakresu w **Date Selector** → *Filter* wykres `pomiary_historia`.
