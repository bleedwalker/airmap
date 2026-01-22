/* AirMap RF frontend (vanilla JS)
 * - loads SVG map
 * - fetches data from FastAPI
 * - colors regions
 * - hover tooltip + info card
 * - live search
 */

const API_BASE = "/api";

// пробуем оба варианта (у тебя то /assets, то /static/assets встречалось)
const SVG_URLS = [
  "/assets/russia_regions.svg",
  "/static/assets/russia_regions.svg",
];

const els = {
  map: document.getElementById("map"),
  tooltip: document.getElementById("tooltip"),
  regionTitle: document.getElementById("regionTitle"),
  regionRank: document.getElementById("regionRank"),
  emissionsValue: document.getElementById("emissionsValue"),
  indexValue: document.getElementById("indexValue"),
  dominantValue: document.getElementById("dominantValue"),
  topMunicipalityValue: document.getElementById("topMunicipalityValue"),
  healthTitle: document.getElementById("healthTitle"),
  healthText: document.getElementById("healthText"),
  searchInput: document.getElementById("searchInput"),
  searchDropdown: document.getElementById("searchDropdown"),
};

function normCode(s) {
  return String(s ?? "")
    .trim()
    .toUpperCase();
}

function toNumber(x) {
  if (x === null || x === undefined) return NaN;
  if (typeof x === "number") return x;
  // на всякий: "12,34" -> 12.34
  const s = String(x).trim().replace(",", ".");
  const v = Number.parseFloat(s);
  return Number.isFinite(v) ? v : NaN;
}

function clamp01(x) {
  if (!Number.isFinite(x)) return 0;
  return Math.max(0, Math.min(1, x));
}

// Color scale: green (clean) -> red (dirty)
function colorForIndex(idx) {
  const v = toNumber(idx);
  if (!Number.isFinite(v)) return "rgba(255,255,255,0.08)";
  const t = clamp01(v / 100);
  const hue = (1 - t) * 120; // 120 green -> 0 red
  return `hsl(${hue} 70% 45%)`;
}

function formatNumber(n) {
  const v = toNumber(n);
  if (!Number.isFinite(v)) return "—";
  return Math.round(v).toLocaleString("ru-RU");
}

function safeText(s) {
  return (s ?? "—").toString();
}

function showTooltip(x, y, html) {
  els.tooltip.innerHTML = html;
  els.tooltip.style.left = `${x + 14}px`;
  els.tooltip.style.top = `${y + 14}px`;
  els.tooltip.hidden = false;
}

function hideTooltip() {
  els.tooltip.hidden = true;
}

function setInfoCard(r) {
  els.regionTitle.textContent = safeText(r.region_name);
  els.regionRank.textContent = safeText(r.rank_by_emissions);
  els.emissionsValue.textContent = formatNumber(r.emissions_tons);

  const idx = toNumber(r.pollution_index);
  els.indexValue.textContent = Number.isFinite(idx) ? idx.toFixed(1) : "—";

  const dom = safeText(r.dominant_pollutant);
  const domT = formatNumber(r.dominant_pollutant_tons);
  els.dominantValue.textContent = dom !== "—" ? `${dom} (${domT} т)` : "—";

  const mun = safeText(r.top_municipality);
  const munT = formatNumber(r.top_municipality_emissions_tons);
  els.topMunicipalityValue.textContent = mun !== "—" ? `${mun} (${munT} т)` : "—";

  els.healthTitle.textContent = safeText(r.health_title || "");
  els.healthText.textContent = safeText(r.health_text || "");
}

function resetInfoCard() {
  els.regionTitle.textContent = "—";
  els.regionRank.textContent = "—";
  els.emissionsValue.textContent = "—";
  els.indexValue.textContent = "—";
  els.dominantValue.textContent = "—";
  els.topMunicipalityValue.textContent = "—";
  els.healthTitle.textContent = "";
  els.healthText.textContent = "";
}

async function fetchText(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status} for ${url}`);
  return await r.text();
}

async function fetchFirstSvg() {
  let lastErr = null;
  for (const url of SVG_URLS) {
    try {
      return await fetchText(url);
    } catch (e) {
      lastErr = e;
    }
  }
  throw lastErr || new Error("SVG not found");
}

async function fetchJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status} for ${url}`);
  return await r.json();
}

function normalizeRegionsPayload(regions) {
  // если API вернул tuples (массивы) — конвертим в объекты по ожидаемому порядку
  if (!Array.isArray(regions) || regions.length === 0) return [];
  if (!Array.isArray(regions[0])) return regions;

  const cols = [
    "region_code",
    "region_name",
    "emissions_tons",
    "pollution_index",
    "dominant_pollutant",
    "dominant_pollutant_tons",
    "top_municipality",
    "top_municipality_emissions_tons",
    "rank_by_emissions",
    "health_title",
    "health_text",
  ];

  return regions.map((row) => {
    const obj = {};
    cols.forEach((c, i) => (obj[c] = row[i]));
    return obj;
  });
}

function focusRegion(mapDiv, codeRaw) {
  const code = normCode(codeRaw);
  const svgEl = mapDiv.querySelector("svg");
  if (!svgEl) return;
  const el = svgEl.getElementById(code) || svgEl.querySelector(`[id="${code}"]`);
  if (!el) return;

  const bbox = el.getBBox();
  const pad = 12;

  const x = Math.max(0, bbox.x - pad);
  const y = Math.max(0, bbox.y - pad);
  const w = bbox.width + pad * 2;
  const h = bbox.height + pad * 2;

  svgEl.setAttribute("viewBox", `${x} ${y} ${w} ${h}`);
}

function resetView(mapDiv, initialViewBox) {
  const svgEl = mapDiv.querySelector("svg");
  if (!svgEl) return;
  svgEl.setAttribute("viewBox", initialViewBox);
}

function renderDropdown(items, onPick) {
  els.searchDropdown.innerHTML = "";
  if (!items.length) {
    els.searchDropdown.hidden = true;
    return;
  }
  items.forEach((it) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = `${it.region_name} (${it.region_code})`;
    btn.addEventListener("click", () => onPick(it));
    els.searchDropdown.appendChild(btn);
  });
  els.searchDropdown.hidden = false;
}

async function main() {
  try {
    const [svgText, rawRegions] = await Promise.all([
      fetchFirstSvg(),
      fetchJSON(`${API_BASE}/regions`),
    ]);

    const regions = normalizeRegionsPayload(rawRegions);

    // нормализуем коды
    const byCode = new Map(
      regions.map((r) => [normCode(r.region_code), r])
    );

    els.map.innerHTML = svgText;

    const svgRoot = els.map.querySelector("svg");
    if (!svgRoot) throw new Error("SVG вставился, но <svg> не найден");

    // запомним исходный viewBox для reset
    const initialViewBox = svgRoot.getAttribute("viewBox") || "0 0 1090 620";

    // берём не только path (на всякий)
    const shapes = Array.from(svgRoot.querySelectorAll("path[id], polygon[id], rect[id]"));

    // базовый стиль
    for (const s of shapes) {
      s.style.setProperty("fill", "rgba(255,255,255,0.06)", "important");
      s.style.setProperty("stroke", "rgba(255,255,255,0.20)", "important");
      s.style.setProperty("stroke-width", "1", "important");
      s.style.cursor = "pointer";
    }

    // красим по данным
    let colored = 0;
    for (const s of shapes) {
      const code = normCode(s.id);
      const r = byCode.get(code);
      if (!r) continue;

      const c = colorForIndex(r.pollution_index);
      s.style.setProperty("fill", c, "important");
      s.setAttribute("fill", c);
      colored += 1;
    }

    console.info(
      `[AirMap] SVG shapes: ${shapes.length}, data rows: ${byCode.size}, colored: ${colored}`
    );

    // Если вдруг 0 — значит 100% mismatch кодов. Тогда хотя бы покажем это в UI.
    if (colored === 0) {
      console.warn("[AirMap] 0 colored. Проблема: region_code из API не совпадает с id в SVG.");
    }

    // hover
    shapes.forEach((s) => {
      s.addEventListener("mousemove", (e) => {
        const code = normCode(s.id);
        const r = byCode.get(code);
        if (!r) return;

        const html = `
          <div><b>${safeText(r.region_name)}</b></div>
          <div class="muted">Код: ${code}</div>
          <div>Выбросы: <b>${formatNumber(r.emissions_tons)}</b> т</div>
          <div>Индекс: <b>${toNumber(r.pollution_index).toFixed ? toNumber(r.pollution_index).toFixed(1) : "—"}</b></div>
        `;
        showTooltip(e.clientX, e.clientY, html);
      });

      s.addEventListener("mouseleave", () => hideTooltip());

      s.addEventListener("click", () => {
        const code = normCode(s.id);
        const r = byCode.get(code);
        if (!r) return;
        setInfoCard(r);
      });
    });

    // dblclick reset
    svgRoot.addEventListener("dblclick", (e) => {
      e.preventDefault();
      resetView(els.map, initialViewBox);
      resetInfoCard();
      hideTooltip();
    });

    // live search (через API /api/search)
    let t = null;
    els.searchInput.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const q = els.searchInput.value.trim();
        if (!q) {
          renderDropdown([], () => {});
          return;
        }
        try {
          const items = await fetchJSON(`${API_BASE}/search?q=${encodeURIComponent(q)}`);
          renderDropdown(items, (picked) => {
            renderDropdown([], () => {});
            els.searchInput.value = picked.region_name;
            const r = byCode.get(normCode(picked.region_code)) || picked;
            setInfoCard(r);
            focusRegion(els.map, picked.region_code);
          });
        } catch (e) {
          console.warn("[AirMap] search failed:", e);
        }
      }, 200);
    });

    document.addEventListener("click", (e) => {
      if (!els.searchDropdown.contains(e.target) && e.target !== els.searchInput) {
        els.searchDropdown.hidden = true;
      }
    });
  } catch (e) {
    console.error(e);
    els.map.innerHTML = `
      <div style="padding:16px; color:#ffd2d2; font-weight:600;">
        Не удалось загрузить карту/данные. Открой консоль (F12) — там будет причина.
      </div>
    `;
  }
}

main();
