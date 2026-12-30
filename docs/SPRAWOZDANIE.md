# Sprawozdanie z projektu — Geoportale i usługi danych przestrzennych (Ćwiczenia 9)

**Temat:** Panel monitoringu jakości powietrza w Małopolsce „na żywo” (ArcGIS Dashboards + API GIOŚ)  
**Prowadząca:** dr inż. Katarzyna Adamek  
**Semestr:** zimowy 2026/2027  
**Grupa w ArcGIS Online:** `Projekt - Geoportale - Gr 10 - 2026`  
**Link do Dashboardu:** https://agh-ust.maps.arcgis.com/apps/dashboards/82d907a7479e46129964761c6a4ecc6a  
**Repozytorium automatyzacji:** https://github.com/PawcioSzym/geoportale-gios-live

---

## 1. Skład grupy i podział obowiązków

Projekt został zrealizowany w wariancie rozszerzonym („na żywo” w oparciu o API GIOŚ z automatyczną aktualizacją danych w ArcGIS Online bez ingerencji człowieka).

| Członek grupy | Zakres obowiązków |
| --- | --- |
| **Paweł Szymański** | Projekt architektury pobierania danych z API GIOŚ v1, przygotowanie skryptu ETL w Pythonie (pobieranie pomiarów 1h i wyliczanie średnich kroczących 24h), konfiguracja synchronizacji z ArcGIS Online REST API oraz harmonogramu w GitHub Actions (co 3h), budowa układu Dashboardu i konfiguracja interakcji (*Actions*). |
| **Maciej Włoczek** | Przygotowanie i weryfikacja warstw w ArcGIS Online, konfiguracja Web Mapy (dobór podkładu, kadru Małopolski, symbolizacji wg oficjalnej skali GIOŚ i okien podręcznych), opracowanie wyrażeń formatowania warunkowego w Arcade, testy interakcji i poprawności przeliczeń względem norm UE/WHO oraz opracowanie sprawozdania. |

---

## 2. Zawartość panelu i kluczowe rozwiązania

Panel prezentuje aktualne i historyczne (przyrostowe) pomiary jakości powietrza dla **6 kompletnych stacji automatycznych w województwie małopolskim** (Kraków: Aleja Krasińskiego, ul. Bujaka, ul. Bulwarowa; Skawina: Os. Ogrody; Tarnów: ul. Bitwy pod Studziankami, ul. Ks. Romana Sitko) dla trzech parametrów w interwale 24h: **PM10**, **PM2.5** oraz **NO₂**, uzupełnionych o oficjalny **Polski Indeks Jakości Powietrza GIOŚ**.

### Elementy zawarte w Dashboardzie
1. **Nagłówek z dwoma selektorami:**
   - **Selektor stacji (`Stacja`)** — rozwijana lista z możliwością wyszukiwania oraz jednoczesnego wyboru jednej lub kilku stacji (filtruje mapę, listę, wszystkie wskaźniki i wykresy).
   - **Selektor zakresu dat (`Okres historii`)** — kalendarz pozwalający zawęzić serię czasową na wykresach do wybranego przedziału dni.
2. **Lista stacji pomiarowych (lewy panel):**
   - Posortowana malejąco według aktualnej średniej 24h **PM10**, tak aby stacje z najwyższym stężeniem zawsze znajdowały się na górze.
   - Włączona **wyszukiwarka tekstowa** (*Search*).
   - Formatowanie warunkowe w **Arcade** wyświetlające kolorową plakietkę indeksu jakości powietrza GIOŚ oraz wartości średnie 24h wszystkich trzech parametrów.
3. **Trzy wskaźniki KPI (górny pasek):**
   - Osobne kafelki dla **PM10 (24h)**, **PM2.5 (24h)** oraz **NO₂ (24h)** pokazujące średnią wartość dla wybranych stacji (lub całej Małopolski, gdy nic nie jest zaznaczone).
   - Dynamiczne formatowanie warunkowe w **Arcade** — zmiana koloru wartości w zależności od poziomu stężenia oraz automatyczne wyliczanie procentu normy dobowej (UE: 50 µg/m³ dla PM10; rekomendacje WHO 2021: 15 µg/m³ dla PM2.5 oraz 25 µg/m³ dla NO₂).
4. **Interaktywna mapa stacji (`Mapa_GIOS_Malopolska_Live`):**
   - Stonowany ciemny podkład (*Ciemne, szare płótno*), dobrany spójnie z ciemnym motywem całego panelu, aby punkty stacji były wyraźnie widoczne.
   - Symbolizacja oparta na wyrażeniu **Arcade** przypisującym oficjalną 6-stopniową paletę kolorów GIOŚ (od ciemnozielonego „Bardzo dobry” po bordowy „Bardzo zły”).
   - Sformatowane **okna podręczne (Pop-ups)** w Arcade: karta stacji z plakietką indeksu, porównaniem średniej 24h z ostatnim odczytem 1h i procentem normy, krótką rekomendacją zdrowotną oraz czasem ostatniego pomiaru i synchronizacji.
   - Dostępne narzędzia mapy: legenda, galeria map bazowych, wyszukiwarka lokalizacji, skala i nawigacja oraz włączone automatyczne odświeżanie warstwy co 15 minut.
5. **Wykresy przebiegu czasowego w zakładkach (dolny panel):**
   - Trzy osobne diagramy szeregowe dla **PM10**, **PM2.5** i **NO₂** spięte w jeden moduł z zakładkami (`PM10 (UE: 50)` | `PM2.5 (WHO: 15)` | `NO₂ (WHO: 25)`). Takie rozwiązanie pozwala obejrzeć wszystkie trzy parametry bez zaśmiecania ekranu.
   - Wykresy pracują na osobnej tabeli historycznej z godzinową agregacją, pionowym kursorem odczytu oraz czerwoną przerywaną linią odniesienia (*Guide*) oznaczającą odpowiednią normę.
6. **Pełna interaktywność (*Actions*):**
   - Kliknięcie stacji na liście lub mapie automatycznie filtruje wszystkie trzy wskaźniki KPI i wykresy czasowe do wybranej stacji oraz przybliża i podświetla ją na mapie.
   - Włączono przycisk szybkiego resetu wszystkich filtrów oraz możliwość zmiany proporcji paneli.

### Z jakich rozwiązań jesteśmy szczególnie zadowoleni
- **Pełna automatyzacja „na żywo” przy zerowym zużyciu kredytów AGOL:** zamiast płatnych harmonogramów w ArcGIS Notebooks wykorzystaliśmy skrypt w Pythonie uruchamiany w **GitHub Actions co 3 godziny** (`cron: 15 */3 * * *`), który komunikuje się bezpośrednio z ArcGIS Online REST API. Spełnia to z dużym zapasem wymóg odświeżania raz na 24h bez ingerencji człowieka i pozwala bezpiecznie zmieścić się w limicie 50 kredytów.
- **Przyrostowe budowanie historii bez duplikatów:** warstwa punktowa `GIOS_Malopolska_Stacje_Live` jest odświeżana jako aktualny stan 6 stacji, natomiast tabela `GIOS_Malopolska_Pomiary_Historia` działa w trybie przyrostowym z kontrolą unikalnego klucza `record_key` (`station_id + czas`). Dzięki temu zakres czasowy na wykresach rośnie automatycznie każdego dnia, zamiast ograniczać się wyłącznie do okna ostatnich kilkudziesięciu godzin z API GIOŚ.
- **Przejrzystość i spójność wizualna:** połączenie ciemnego motywu, zakładek dla trzech wykresów, wyszukiwarki na liście i formatowania warunkowego w Arcade (na bazie materiałów pomocniczych z instrukcji) sprawia, że dashboard jest czytelny na jednym ekranie bez nadmiaru okien.

---

## 3. Ograniczenia, trudności i napotkane problemy

1. **Brak gotowych średnich 24h w API GIOŚ „na żywo”:**
   - Publiczne API GIOŚ zwraca wyłącznie surowe odczyty godzinowe (1h) oraz osobny indeks jakości powietrza. Aby spełnić wymaganie prezentacji **PM10, PM2.5 i NO₂ w interwale 24h**, skrypt ETL dla każdej godziny samodzielnie wylicza średnią kroczącą z ostatnich 24 odczytów godzinowych (z uwzględnieniem ewentualnych braków danych pojedynczych godzin).
2. **Niekompletność części stacji w API live:**
   - Część stacji w Małopolsce korzysta ze stanowisk manualnych (w API live nie zwracają bieżących odczytów) albo nie mierzy jednocześnie wszystkich trzech wybranych parametrów (PM10, PM2.5 i NO₂). Z tego powodu w pipeline'ie zastosowano automatyczną selekcję stacji posiadających komplet aktywnych sensorów automatycznych — wyłoniono 6 stacji (spełniając wymóg minimum 5 stacji).
3. **Krótkie okno historyczne w API live (~67 godzin wstecz):**
   - API GIOŚ udostępnia jednorazowo jedynie niespełna 3 ostatnie doby pomiarów. Aby nie mieć wyłącznie krótkiego wycinka czasu, stworzyliśmy mechanizm przyrostowego dopisywania danych do tabeli historii w AGOL.
   - Podczas prac testowych w tabeli historii pozostały jednak starsze rekordy startowe (z 14–16 grudnia) obok danych bieżących zbieranych od 26 grudnia, co tworzyło na wykresie nienaturalną, 10-dniową pustą lukę. Ponowne pełne odbudowanie tabeli z API skasowałoby także poprawne pomiary z 26–27 grudnia. Problem rozwiązaliśmy przez selektywne usunięcie wyłącznie rekordów sprzed 20 grudnia z użyciem zapytania do ArcGIS REST API (`deleteFeatures` po `ObjectId`), zachowując ciągły szereg pomiarów.
4. **Wykorzystanie narzędzi AI jako wsparcia technicznego:**
   - Przy części zagadnień technicznych wykraczających poza podstawowy interfejs ArcGIS Online (m.in. przygotowanie selektywnego czyszczenia rekordów tabeli historii przez REST API, dopracowanie formatowania HTML/CSS w wyrażeniach Arcade oraz weryfikacja struktury definicji Dashboardu przed publikacją) wspomagaliśmy się narzędziami AI. Każde rozwiązanie zostało następnie przez nas przetestowane w działającym dashboardzie i zweryfikowane pod kątem poprawności danych względem API GIOŚ.
5. **Brak danych wielomiesięcznych z całego roku 2025:**
   - Zgodnie z uwagą z instrukcji dla wariantu „na żywo” zrezygnowaliśmy z osobnego dashboardu dla archiwów rocznych z 2025 r., skupiając się na jednym dopracowanym panelu z automatycznie rosnącą historią pomiarów bieżących.
