# Gotowe wyrażenia ArcGIS Arcade (kopiuj–wklej)

Wszystkie wyrażenia są dopasowane 1:1 do kolumn warstwy **`stacje_live`** wygenerowanej przez `scripts/run_pipeline.py`.

---

## 1. Web Map → Symbolizacja (Styles → Expression)

Kategoryzuje każdą stację według oficjalnego **Polskiego Indeksu Jakości Powietrza GIOŚ** (z awaryjnym wyliczeniem ze średniej 24h PM10, gdyby indeks był pusty).

**Gdzie wkleić:** Map Viewer → warstwa `stacje_live` → **Styles** → **+ Expression** → wybierz typ **Types (Unique symbols)**.

```javascript
var idx = $feature.aqi_value;
var label = $feature.aqi_label;

if (!IsEmpty(label) && label != "Brak danych") {
  return label;
}

var pm10 = $feature.pm10_24h;
if (IsEmpty(pm10)) {
  return "Brak danych";
}

return When(
  pm10 <= 20, "Bardzo dobry",
  pm10 <= 50, "Dobry",
  pm10 <= 80, "Umiarkowany",
  pm10 <= 110, "Dostateczny",
  pm10 <= 150, "Zły",
  "Bardzo zły"
);
```

### Zalecana oficjalna paleta kolorów GIOŚ (ustaw przy symbolach):

| Kategoria | Kolor HEX | Opis |
| --- | --- | --- |
| Bardzo dobry | `#57B108` | Ciemna zieleń |
| Dobry | `#B0DD10` | Jasna zieleń |
| Umiarkowany | `#FFD911` | Żółty |
| Dostateczny | `#E58100` | Pomarańczowy |
| Zły | `#E50000` | Czerwony |
| Bardzo zły | `#990000` | Bordowy |
| Brak danych | `#808080` | Szary |

---

## 2. Web Map → Okno podręczne (Pop-ups → Add content → Arcade)

Wyświetla elegancką, kolorową kartę stacji z:
- plakietką indeksu jakości powietrza GIOŚ,
- tabelą **średnich 24h** vs **odczyt 1h** vs **% normy** dla PM10, PM2.5 i NO₂,
- konkretną rekomendacją zdrowotną,
- czasem ostatniego pomiaru i ostatniej automatycznej synchronizacji.

**Gdzie wkleić:** Map Viewer → warstwa `stacje_live` → **Pop-ups** → usuń domyślną listę pól → **Add content → Arcade**.

```javascript
var aqi = DefaultValue($feature.aqi_label, "Brak danych");
var aqiVal = DefaultValue($feature.aqi_value, -1);

var badgeBg = When(
  aqiVal == 0, "#57B108",
  aqiVal == 1, "#B0DD10",
  aqiVal == 2, "#FFD911",
  aqiVal == 3, "#E58100",
  aqiVal == 4, "#E50000",
  aqiVal == 5, "#990000",
  "#808080"
);

var badgeText = IIf(aqiVal == 1 || aqiVal == 2, "#1A1A1A", "#FFFFFF");

var advice = When(
  aqiVal == 0, "Powietrze bardzo czyste — idealne warunki do aktywności na zewnątrz.",
  aqiVal == 1, "Jakość powietrza dobra — warunki bezpieczne dla wszystkich.",
  aqiVal == 2, "Jakość umiarkowana — osoby wrażliwe powinny ograniczyć intensywny wysiłek.",
  aqiVal == 3, "Jakość dostateczna — ogranicz dłuższy pobyt na zewnątrz.",
  aqiVal == 4, "Zła jakość powietrza — unikaj aktywności na zewnątrz, zamknij okna.",
  aqiVal == 5, "Alarmowo zła jakość powietrza — pozostań w pomieszczeniach!",
  "Brak aktualnej klasyfikacji indeksu GIOŚ."
);

function fmt(val) {
  return IIf(IsEmpty(val), "b.d.", Text(Round(val, 1), "#0.0") + " µg/m³");
}

function fmtPct(val) {
  if (IsEmpty(val)) return "—";
  var color = IIf(val > 100, "#D32F2F", "#2E7D32");
  return "<span style='color:" + color + ";font-weight:bold;'>" + Text(Round(val, 0)) + "%</span>";
}

var html =
  "<div style='font-family:Arial,sans-serif;font-size:13px;'>" +
    "<div style='margin-bottom:8px;padding:6px 10px;border-radius:6px;background:" + badgeBg + ";color:" + badgeText + ";font-weight:bold;text-align:center;'>" +
      "Indeks GIOŚ: " + aqi +
    "</div>" +
    "<div style='margin-bottom:8px;color:#444;'>" +
      "<b>Miasto:</b> " + $feature.city + " (" + $feature.district + ")<br/>" +
      "<b>Adres:</b> " + DefaultValue($feature.street, "—") + "<br/>" +
      "<b>Kod stacji:</b> " + $feature.station_code +
    "</div>" +
    "<table style='width:100%;border-collapse:collapse;margin-bottom:8px;'>" +
      "<tr style='background:#f2f2f2;border-bottom:1px solid #ccc;'>" +
        "<th style='text-align:left;padding:4px;'>Parametr</th>" +
        "<th style='text-align:right;padding:4px;'>Śr. 24h</th>" +
        "<th style='text-align:right;padding:4px;'>Ostatnia 1h</th>" +
        "<th style='text-align:right;padding:4px;'>% normy</th>" +
      "</tr>" +
      "<tr style='border-bottom:1px solid #eee;'>" +
        "<td style='padding:4px;'><b>PM10</b> (UE: 50)</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.pm10_24h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.pm10_1h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmtPct($feature.pm10_24h_pct) + "</td>" +
      "</tr>" +
      "<tr style='border-bottom:1px solid #eee;'>" +
        "<td style='padding:4px;'><b>PM2.5</b> (WHO: 15)</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.pm25_24h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.pm25_1h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmtPct($feature.pm25_24h_pct) + "</td>" +
      "</tr>" +
      "<tr>" +
        "<td style='padding:4px;'><b>NO₂</b> (WHO: 25)</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.no2_24h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmt($feature.no2_1h) + "</td>" +
        "<td style='text-align:right;padding:4px;'>" + fmtPct($feature.no2_24h_pct) + "</td>" +
      "</tr>" +
    "</table>" +
    "<div style='padding:6px 8px;background:#f7f9fb;border-left:3px solid " + badgeBg + ";font-size:12px;'>" +
      advice +
    "</div>" +
    "<div style='margin-top:6px;font-size:11px;color:#777;'>" +
      "Pomiar: " + Text($feature.measured_at, "DD.MM.YYYY HH:mm") + " UTC | Sync: " + Text($feature.updated_at, "DD.MM.YYYY HH:mm") + " UTC" +
    "</div>" +
  "</div>";

return {
  type: "text",
  text: html
};
```

---

## 3. Dashboard → Formatowanie warunkowe Wskaźników (Indicator → Advanced formatting)

### 3A. Wskaźnik PM10 (średnia 24h, norma UE = 50 µg/m³)
**Konfiguracja Data:** Layer = `stacje_live`, Statistic = **Average**, Field = `pm10_24h`.  
**Wklej w:** Indicator → **Enable Advanced Formatting**.

```javascript
var val = $datapoint["avg_pm10_24h"];
var norm = 50;

var color = When(
  IsEmpty(val), "#808080",
  val <= 20, "#57B108",
  val <= 50, "#9CCB19",
  val <= 80, "#F5B800",
  val <= 110, "#E58100",
  "#E50000"
);

var status = When(
  IsEmpty(val), "Brak danych",
  val <= norm, "W normie UE (" + Text(Round((val / norm) * 100, 0)) + "% normy 50 µg/m³)",
  "PRZEKROCZENIE UE (" + Text(Round((val / norm) * 100, 0)) + "% normy 50 µg/m³)"
);

return {
  middleText: IIf(IsEmpty(val), "—", Text(Round(val, 1), "#0.0") + " µg/m³"),
  middleTextColor: color,
  topText: "PM10 — średnia 24h",
  topTextColor: "#B0BEC5",
  bottomText: status,
  bottomTextColor: color,
  backgroundColor: ""
};
```

*(Uwaga: jeśli w edytorze Arcade po prawej stronie zmienna nazywa się nieco inaczej niż `$datapoint["avg_pm10_24h"]`, kliknij nazwę z panelu `Globals -> $datapoint` i podmień w 1. linijce!)*

### 3B. Wskaźnik PM2.5 (średnia 24h, rekomendacja WHO 2021 = 15 µg/m³)
**Konfiguracja Data:** Layer = `stacje_live`, Statistic = **Average**, Field = `pm25_24h`.

```javascript
var val = $datapoint["avg_pm25_24h"];
var norm = 15;

var color = When(
  IsEmpty(val), "#808080",
  val <= 13, "#57B108",
  val <= 15, "#9CCB19",
  val <= 35, "#F5B800",
  val <= 55, "#E58100",
  "#E50000"
);

var status = When(
  IsEmpty(val), "Brak danych",
  val <= norm, "W normie WHO (" + Text(Round((val / norm) * 100, 0)) + "% z 15 µg/m³)",
  "Powyżej WHO (" + Text(Round((val / norm) * 100, 0)) + "% z 15 µg/m³)"
);

return {
  middleText: IIf(IsEmpty(val), "—", Text(Round(val, 1), "#0.0") + " µg/m³"),
  middleTextColor: color,
  topText: "PM2.5 — średnia 24h",
  topTextColor: "#B0BEC5",
  bottomText: status,
  bottomTextColor: color,
  backgroundColor: ""
};
```

### 3C. Wskaźnik NO₂ (średnia 24h, rekomendacja WHO 2021 = 25 µg/m³)
**Konfiguracja Data:** Layer = `stacje_live`, Statistic = **Average**, Field = `no2_24h`.

```javascript
var val = $datapoint["avg_no2_24h"];
var norm = 25;

var color = When(
  IsEmpty(val), "#808080",
  val <= 25, "#57B108",
  val <= 40, "#9CCB19",
  val <= 100, "#F5B800",
  val <= 150, "#E58100",
  "#E50000"
);

var status = When(
  IsEmpty(val), "Brak danych",
  val <= norm, "W normie WHO (" + Text(Round((val / norm) * 100, 0)) + "% z 25 µg/m³)",
  "Powyżej WHO (" + Text(Round((val / norm) * 100, 0)) + "% z 25 µg/m³)"
);

return {
  middleText: IIf(IsEmpty(val), "—", Text(Round(val, 1), "#0.0") + " µg/m³"),
  middleTextColor: color,
  topText: "NO₂ — średnia 24h",
  topTextColor: "#B0BEC5",
  bottomText: status,
  bottomTextColor: color,
  backgroundColor: ""
};
```

---

## 4. Dashboard → Formatowanie warunkowe Listy stacji (List → Enable Advanced Formatting)

**Konfiguracja Data:** Layer = `stacje_live`, Sort by = `pm10_24h` (Descending), **Search: ON** (włącz wyszukiwanie w zakładce List!).

**Kod Arcade (Advanced Formatting):**

```javascript
var aqiVal = DefaultValue($datapoint["aqi_value"], -1);

var badgeBg = When(
  aqiVal == 0, "#57B108",
  aqiVal == 1, "#B0DD10",
  aqiVal == 2, "#FFD911",
  aqiVal == 3, "#E58100",
  aqiVal == 4, "#E50000",
  aqiVal == 5, "#990000",
  "#808080"
);

var badgeFg = IIf(aqiVal == 1 || aqiVal == 2, "#1A1A1A", "#FFFFFF");

return {
  backgroundColor: "",
  textColor: "",
  attributes: {
    badgeBg: badgeBg,
    badgeFg: badgeFg,
    pm10Text: IIf(IsEmpty($datapoint["pm10_24h"]), "b.d.", Text(Round($datapoint["pm10_24h"], 1), "#0.0")),
    pm25Text: IIf(IsEmpty($datapoint["pm25_24h"]), "b.d.", Text(Round($datapoint["pm25_24h"], 1), "#0.0")),
    no2Text: IIf(IsEmpty($datapoint["no2_24h"]), "b.d.", Text(Round($datapoint["no2_24h"], 1), "#0.0"))
  }
};
```

**Szablon HTML elementu Listy (Line item template → przełącz na widok `Source`):**

```html
<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
  <span style="font-weight:bold;font-size:14px;">{station_name}</span>
  <span style="padding:2px 8px;border-radius:10px;font-size:11px;font-weight:bold;background:{expression/badgeBg};color:{expression/badgeFg};">
    {aqi_label}
  </span>
</div>
<div style="font-size:12px;opacity:0.85;">
  PM10 (24h): <b>{expression/pm10Text}</b> &nbsp;|&nbsp;
  PM2.5 (24h): <b>{expression/pm25Text}</b> &nbsp;|&nbsp;
  NO₂ (24h): <b>{expression/no2Text}</b> µg/m³
</div>
```
