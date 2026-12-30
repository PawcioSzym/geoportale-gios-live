# Dokumentacja techniczna — Dashboard Jakości Powietrza w Małopolsce (GIOŚ Live)

Dokument opisuje kompletną architekturę rozwiązania: od pobrania surowych pomiarów z API GIOŚ v1, przez przetworzenie w Pythonie i automatyczną synchronizację z ArcGIS Online, po konfigurację Web Mapy, wyrażeń Arcade i interakcji w ArcGIS Dashboards.

---

## 1. Przegląd architektury (przepływ danych)

```text
API GIOŚ v1 (https://api.gios.gov.pl/pjp-api/v1/rest/)
  ├─ /station/findAll         -> lista stacji w Małopolsce
  ├─ /station/sensors/{id}    -> wykrycie aktywnych sensorów automatycznych (PM10, PM2.5, NO2)
  ├─ /data/getData/{sensorId} -> ostatnie ~67h pomiarów godzinowych (1h)
  └─ /aqindex/getIndex/{id}   -> Polski Indeks Jakości Powietrza (skala 0–5)
           │
           ▼  GitHub Actions (.github/workflows/update-gios-agol.yml) — cron co 3h
scripts/run_pipeline.py
  ├─ scripts/gios_etl.py      -> czyszczenie, konwersja czasu CET/CEST -> UTC, średnie kroczące 24h
  └─ scripts/sync_agol.py     -> wysyłka do ArcGIS Online przez REST API (bez ArcGIS Notebooks)
           │
           ▼  ArcGIS Online (agh-ust.maps.arcgis.com) — grupa: Projekt - Geoportale - Gr 10 - 2026
  ├─ GIOS_Malopolska_Stacje_Live (Feature Layer, 6 punktów)      -> pełne odświeżenie co 3h
  ├─ GIOS_Malopolska_Pomiary_Historia (Hosted Table, przyrostowa)-> dopisywanie nowych godzin (deduplikacja)
  ├─ Mapa_GIOS_Malopolska_Live (Web Map)                         -> symbolizacja GIOŚ + Pop-upy Arcade + refresh 15 min
  └─ Dashboard_GIOS_Malopolska_Live (ArcGIS Dashboard)           -> KPI, lista, mapa, 3 wykresy w zakładkach, filtry
```

### Dlaczego GitHub Actions zamiast ArcGIS Notebooks?
- Zadania cykliczne w ArcGIS Notebooks zużywają kredyty ArcGIS Online, a konta studenckie mają limit **50 kredytów**.
- Harmonogram w **GitHub Actions** (`cron: "15 */3 * * *"`, 8 uruchomień dziennie, 15 min po pełnej godzinie, aby GIOŚ zdążył opublikować odczyt) działa w chmurze całkowicie bez ingerencji człowieka i zużywa **0 kredytów AGOL**.
- Dane uwierzytelniające (`ARCGIS_USERNAME`, `ARCGIS_PASSWORD`, `ARCGIS_PORTAL_URL`, URL-e warstw) przechowywane są wyłącznie w zaszyfrowanych **GitHub Secrets** — nigdy w kodzie repozytorium.

---

## 2. Wybrane stacje i parametry

### 6 kompletnych stacji automatycznych (wymóg: min. 5)
Skrypt automatycznie odrzuca stacje ze stanowiskami manualnymi (które w API live zwracają 0 rekordów) oraz stacje nieposiadające jednocześnie wszystkich 3 wymaganych sensorów:

| ID stacji | Nazwa stacji | Miasto |
| --- | --- | --- |
| `400` | Kraków, Aleja Krasińskiego | Kraków |
| `401` | Kraków, ul. Bujaka | Kraków |
| `402` | Kraków, ul. Bulwarowa | Kraków |
| `437` | Skawina, Os. Ogrody | Skawina |
| `444` | Tarnów, ul. Bitwy pod Studziankami | Tarnów |
| `10120` | Tarnów, ul. Ks. Romana Sitko | Tarnów |

### Parametry i normy odniesienia (interwał 24h)
API GIOŚ „na żywo” dostarcza wyłącznie pomiary **1-godzinne**. Moduł `scripts/gios_etl.py` dla każdej godziny wylicza **średnią kroczącą z ostatnich 24 godzin** (`*_24h`) oraz procent normy (`*_24h_pct`):

| Parametr | Pole 24h | Pole 1h | Norma dobowa | Źródło normy |
| --- | --- | --- | --- | --- |
| **PM10** | `pm10_24h` | `pm10_1h` | **50 µg/m³** | Norma dobowa UE / PL |
| **PM2.5** | `pm25_24h` | `pm25_1h` | **15 µg/m³** | Rekomendacja dobowa WHO 2021 |
| **NO₂** | `no2_24h` | `no2_1h` | **25 µg/m³** | Rekomendacja dobowa WHO 2021 |

Dodatkowo każda stacja otrzymuje oficjalny **Polski Indeks Jakości Powietrza GIOŚ** (`aqi_value` 0–5, `aqi_label` od *Bardzo dobry* do *Bardzo zły*). Gdyby API GIOŚ chwilowo zwróciło pusty indeks, funkcja `estimate_aqi_from_24h()` wyznacza awaryjną klasyfikację na podstawie progów stężeń.

---

## 3. Jak działa synchronizacja z ArcGIS Online (`scripts/sync_agol.py`)

Skrypt używa wyłącznie biblioteki `requests` i komunikuje się bezpośrednio z ArcGIS Online REST API:

1. **Autoryzacja:** pobiera tymczasowy token przez `/sharing/rest/generateToken` (dla konta wbudowanego) lub OAuth 2.0 `/sharing/rest/oauth2/token` (dla kont SSO).
2. **Odczyt schematu warstwy (`?f=json`):** automatycznie wykrywa, czy cel jest warstwą punktową (`Feature Layer`), czy tabelą bez geometrii (`Table`) oraz jakie typy mają pola dat.
3. **Warstwa `GIOS_Malopolska_Stacje_Live` (6 punktów):**
   - Czyści stare 6 punktów (`/truncate` lub fallback `/deleteFeatures`) i wgrywa świeże 6 punktów (`/addFeatures`).
   - Zabezpieczenie: nigdy nie czyści warstwy, jeśli API GIOŚ zwróciłoby pustą listę (ochrona przed awarią zewnętrznego API).
4. **Tabela `GIOS_Malopolska_Pomiary_Historia` (szereg czasowy):**
   - Działa **przyrostowo (*incremental*)** — **nie kasuje wcześniejszych dni!**
   - Pobiera istniejące wartości klucza `record_key` (np. `400_2026-12-29T23:00:00Z`) z obsługą paginacji i dopisuje wyłącznie nowe godziny.
   - Dzięki temu **zakres wykresu rośnie automatycznie każdego dnia** (mimo że pojedyncze zapytanie do API GIOŚ zwraca tylko ~67 godzin wstecz).
   - Przy 6 stacjach × 24 godziny przybywa dokładnie **144 rekordy dziennie**.
   - **Uwaga o czyszczeniu danych startowych:** po pierwszych testach w tabeli zostały rekordy seedowe z 14–16 grudnia obok ciągłych danych zbieranych od 26 grudnia, co tworzyło 10-dniową pustą lukę na wykresie. Usunięto wybiórczo wyłącznie 342 rekordy sprzed 20 grudnia (`deleteFeatures` po `ObjectId`), zachowując ciągły szereg od 26 grudnia.

---

## 4. Konfiguracja Web Mapy i wyrażeń Arcade (`arcade/arcade_wyrazenia.md`)

### Web Mapa (`Mapa_GIOS_Malopolska_Live`)
- **Podkład:** *Ciemne, szare płótno* (Dark Gray Canvas), spójny z ciemnym motywem Dashboardu.
- **Kadr startowy:** korytarz Kraków – Skawina – Tarnów (wszystkie 6 stacji widoczne od razu w dobrej skali).
- **Auto-odświeżanie:** `refreshInterval = 15` minut (otwarty dashboard sam pobiera nowe dane bez odświeżania przeglądarki).
- **Symbolizacja (Arcade — Unique Values):** punkty 12 pt z białą obwódką, kolorowane według oficjalnej palety GIOŚ:
  - Bardzo dobry (`#57B108`), Dobry (`#B0DD10`), Umiarkowany (`#FFD911`), Dostateczny (`#E58100`), Zły (`#E50000`), Bardzo zły (`#990000`), Brak danych (`#808080`).
- **Okno podręczne (Pop-up — Arcade HTML):** karta stacji zawierająca:
  - kolorowy nagłówek z indeksem GIOŚ,
  - dane lokalizacyjne (miasto, powiat, ulica, kod stacji),
  - tabelę porównującą średnią 24h, ostatni odczyt 1h i `% normy` (na zielono w normie, na czerwono przy przekroczeniu),
  - rekomendację zdrowotną dopasowaną do poziomu indeksu,
  - znacznik czasu ostatniego pomiaru i ostatniej synchronizacji (UTC).

---

## 5. Struktura i interaktywność Dashboardu (`Dashboard_GIOS_Malopolska_Live`)

### Układ ekranu (motyw ciemny)
- **Nagłówek:** tytuł, podtytuł + **2 selektory**:
  - `Stacja` (Category Selector — rozwijana lista z wyszukiwarką i wyborem wielu stacji),
  - `Okres historii` (Date Selector — kalendarz zakresu dat dla wykresów).
- **Lewa kolumna (28% szerokości):** **Lista stacji** posortowana malejąco wg `pm10_24h`, z włączoną wyszukiwarką (*Search*) oraz formatowaniem warunkowym Arcade (kolorowa plakietka indeksu GIOŚ + wartości PM10, PM2.5, NO₂).
- **Prawa kolumna (72% szerokości):**
  - **Góra (20% wysokości):** **3 wskaźniki KPI** (`PM10`, `PM2.5`, `NO₂` — średnia 24h) z formatowaniem warunkowym Arcade (dynamiczny kolor + tekst `% normy UE/WHO`).
  - **Środek (44% wysokości):** **Mapa stacji** z narzędziami (legenda, galeria map bazowych, wyszukiwarka, lokalizacja, skala, nawigacja).
  - **Dół (36% wysokości):** **3 wykresy czasowe spięte w zakładki** (`PM10 (UE: 50)` | `PM2.5 (WHO: 15)` | `NO₂ (WHO: 25)`), każdy z agregacją godzinową, osią Y od `0`, pionowym kursorem i czerwoną przerywaną linią normy (*Guide*).
- Dodatkowo włączono przycisk **resetu filtrów** (prawy dolny róg), **tryb pełnoekranowy** (*focus mode*) na mapie i wykresach oraz ręczną zmianę rozmiaru paneli.

### Schemat interakcji (*Actions*)
| Źródło akcji | Zdarzenie | Efekt w Dashboardzie |
| --- | --- | --- |
| **Lista stacji** | Kliknięcie stacji | Filtruje 3 wskaźniki KPI i 3 wykresy (po `station_id`) + przybliża (*Zoom*) i podświetla (*Flash*) stację na mapie. |
| **Mapa (warstwa stacji)** | Kliknięcie punktu | Otwiera okno podręczne (Pop-up) + filtruje listę, 3 wskaźniki i 3 wykresy (po `station_id`). |
| **Selektor `Stacja` (nagłówek)** | Wybór 1 lub kilku stacji | Filtruje mapę, listę, 3 wskaźniki i 3 wykresy (po `station_name`). |
| **Selektor `Okres historii` (nagłówek)** | Wybór zakresu dat | Filtruje wszystkie 3 wykresy czasowe (po `measured_at`). |

---

## 6. Szybkie FAQ techniczne

- **Dlaczego tabela historii nie ma geometrii?**  
  Dodanie jej jako *Hosted Table* (bez współrzędnych dla każdego z setek wierszy godzinowych) oszczędza pamięć i kredyty AGOL, a relacja ze stacjami działa po wspólnym polu `station_id` / `station_name`.
- **Dlaczego linia normy 50 µg/m³ na wykresie PM10 pojawia się dopiero przy wyższych stężeniach?**  
  Oś Y wykresów skaluje się dynamicznie od `0` do maksimum z danych (nie ustawiono sztywnego `max = 55`), dzięki czemu przy czystym powietrzu widać dokładny przebieg krzywej, a przy zimowych epizodach smogowych powyżej 50 µg/m³ wykres nie ucina szczytów.
- **Jak działa strefa czasowa?**  
  API GIOŚ zwraca czas lokalny (`Europe/Warsaw`), funkcja `warsaw_str_to_utc()` w `gios_etl.py` przelicza go z uwzględnieniem czasu letniego/zimowego na UTC (standard wymagany przez ArcGIS Online), a Dashboard wyświetla daty w strefie czasowej przeglądarki użytkownika (`timeZone: "system"`).
- **Kto ma dostęp do zasobów w AGOL?**  
  Wszystkie 4 elementy (`GIOS_Malopolska_Stacje_Live`, `GIOS_Malopolska_Pomiary_Historia`, `Mapa_GIOS_Malopolska_Live`, `Dashboard_GIOS_Malopolska_Live`) są udostępnione w grupie współedycji `Projekt - Geoportale - Gr 10 - 2026`.
