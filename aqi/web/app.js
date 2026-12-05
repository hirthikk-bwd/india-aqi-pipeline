const state = { cities: [], city: "delhi", days: 30, rows: [] };
const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });
const dateLong = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const dateShort = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

function asDate(value) {
  return new Date(`${value}T00:00:00Z`);
}

function showNumber(value) {
  return value === null || value === undefined || !Number.isFinite(Number(value))
    ? "—"
    : number.format(Number(value));
}

function categoryTone(category = "") {
  const text = category.toLowerCase();
  if (text.includes("hazardous") || text.includes("very unhealthy")) return "critical";
  if (text.includes("unhealthy")) return "unhealthy";
  if (text.includes("moderate")) return "moderate";
  return "good";
}

function setApiState(online) {
  const element = $("api-state");
  element.classList.toggle("offline", !online);
  element.querySelector("span:last-child").textContent = online ? "API ONLINE" : "API OFFLINE";
}

function renderCities() {
  const list = $("city-list");
  list.replaceChildren();
  $("city-count").textContent = String(state.cities.length).padStart(2, "0");

  state.cities.forEach((city, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "city-option";
    button.dataset.city = city.slug;
    button.setAttribute("aria-pressed", String(city.slug === state.city));

    const ordinal = document.createElement("span");
    ordinal.className = "city-ordinal";
    ordinal.textContent = String(index + 1).padStart(2, "0");
    const name = document.createElement("span");
    name.className = "city-option-name";
    name.textContent = city.name;
    const dot = document.createElement("span");
    dot.className = "city-option-dot";
    dot.setAttribute("aria-hidden", "true");

    button.append(ordinal, name, dot);
    button.addEventListener("click", () => selectCity(city.slug));
    list.append(button);
  });
}

function formatDate(value, formatter = dateLong) {
  return formatter.format(asDate(value));
}

function renderLatest(row) {
  const city = state.cities.find((item) => item.slug === state.city);
  $("city-name").textContent = city?.name ?? state.city;
  $("latest-date").textContent = formatDate(row.date);
  $("latest-pm25").textContent = showNumber(row.avg_pm2_5);
  $("latest-pm10").textContent = showNumber(row.avg_pm10);
  $("latest-aqi").textContent = showNumber(row.worst_us_aqi);
  $("latest-hours").textContent = showNumber(row.hours_reported);
  $("coverage-fill").style.width = `${Math.max(0, Math.min(100, Number(row.hours_reported) / 24 * 100))}%`;
  $("aqi-category").textContent = row.aqi_category || "Latest daily maximum";

  const badge = $("category-badge");
  badge.textContent = row.aqi_category || "Category unavailable";
  badge.className = `category-badge tone-${categoryTone(row.aqi_category)}`;
  $("city-summary").dataset.tone = categoryTone(row.aqi_category);
}

function renderSummaryAccent(rows) {
  const accent = $("summary-accent");
  accent.replaceChildren();
  const values = rows.map((row) => Number(row.avg_pm2_5)).filter(Number.isFinite);
  if (!values.length) return;
  const max = Math.max(...values, 1);
  values.forEach((value) => {
    const bar = document.createElement("span");
    bar.style.height = `${10 + (value / max) * 62}px`;
    bar.style.opacity = String(0.35 + (value / max) * 0.55);
    accent.append(bar);
  });
}

function svgElement(name, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
  return node;
}

function renderChart(rows) {
  const svg = $("pm-chart");
  svg.replaceChildren();
  $("chart-empty").hidden = rows.length > 0;
  svg.hidden = rows.length === 0;
  if (!rows.length) return;

  const width = 760;
  const height = 250;
  const pad = { top: 18, right: 14, bottom: 34, left: 44 };
  const chartWidth = width - pad.left - pad.right;
  const chartHeight = height - pad.top - pad.bottom;
  const values = rows.map((row) => Number(row.avg_pm2_5)).filter(Number.isFinite);
  if (!values.length) return;

  const ceiling = Math.max(10, Math.ceil(Math.max(...values) / 10) * 10);
  const x = (index) => pad.left + (rows.length === 1 ? chartWidth / 2 : (index / (rows.length - 1)) * chartWidth);
  const y = (value) => pad.top + chartHeight - (value / ceiling) * chartHeight;

  for (let tick = 0; tick <= 4; tick += 1) {
    const value = (ceiling / 4) * tick;
    const lineY = y(value);
    svg.append(svgElement("line", { x1: pad.left, y1: lineY, x2: width - pad.right, y2: lineY, class: "chart-gridline" }));
    const label = svgElement("text", { x: pad.left - 12, y: lineY + 4, "text-anchor": "end", class: "chart-y-label" });
    label.textContent = number.format(value);
    svg.append(label);
  }

  const points = rows.map((row, index) => [x(index), y(Number(row.avg_pm2_5))]);
  const line = points.map((point, index) => `${index === 0 ? "M" : "L"}${point[0]},${point[1]}`).join(" ");
  const area = `${line} L${points.at(-1)[0]},${pad.top + chartHeight} L${points[0][0]},${pad.top + chartHeight} Z`;
  svg.append(svgElement("path", { d: area, class: "chart-area" }));
  svg.append(svgElement("path", { d: line, class: "chart-line" }));

  points.forEach(([pointX, pointY], index) => {
    const circle = svgElement("circle", { cx: pointX, cy: pointY, r: index === points.length - 1 ? 5 : 3.5, class: index === points.length - 1 ? "chart-point chart-point-latest" : "chart-point" });
    const title = svgElement("title");
    title.textContent = `${formatDate(rows[index].date)} · ${showNumber(rows[index].avg_pm2_5)} µg/m³`;
    circle.append(title);
    svg.append(circle);
  });

  const xLabels = rows.length === 1 ? [0] : [0, Math.floor((rows.length - 1) / 2), rows.length - 1];
  [...new Set(xLabels)].forEach((index) => {
    const label = svgElement("text", { x: x(index), y: height - 6, "text-anchor": index === 0 ? "start" : index === rows.length - 1 ? "end" : "middle", class: "chart-x-label" });
    label.textContent = formatDate(rows[index].date, dateShort);
    svg.append(label);
  });
}

function renderReadings(rows) {
  const body = $("readings-body");
  body.replaceChildren();
  if (!rows.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 6;
    cell.className = "table-loading";
    cell.textContent = "No readings available for this period.";
    row.append(cell);
    body.append(row);
    return;
  }

  [...rows].reverse().forEach((item) => {
    const row = document.createElement("tr");
    const cells = [
      formatDate(item.date),
      showNumber(item.avg_pm2_5),
      showNumber(item.max_pm2_5),
      showNumber(item.avg_pm10),
      showNumber(item.hours_reported),
    ];
    cells.forEach((value, index) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (index > 0 && index < 4) cell.className = "numeric-cell";
      row.append(cell);
    });
    const category = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `table-category tone-${categoryTone(item.aqi_category)}`;
    badge.textContent = item.aqi_category || "—";
    category.append(badge);
    row.append(category);
    body.append(row);
  });
}

function renderData(payload) {
  state.rows = payload.data;
  renderSummaryAccent(state.rows);
  const latest = state.rows.at(-1);
  if (latest) renderLatest(latest);
  else {
    $("city-name").textContent = state.cities.find((item) => item.slug === state.city)?.name ?? state.city;
    $("latest-date").textContent = "No observations yet";
    $("latest-pm25").textContent = "—";
    $("latest-pm10").textContent = "—";
    $("latest-aqi").textContent = "—";
    $("latest-hours").textContent = "—";
    $("coverage-fill").style.width = "0%";
    $("category-badge").textContent = "Awaiting data";
    $("category-badge").className = "category-badge tone-neutral";
    $("city-summary").dataset.tone = "neutral";
  }

  $("chart-count").textContent = `${state.rows.length} ${state.rows.length === 1 ? "READING" : "READINGS"}`;
  $("chart-subtitle").textContent = `${state.rows.length} daily observations · last ${payload.days} days`;

  $("table-range").textContent = state.rows.length ? `${state.rows.length} OBSERVATIONS` : "NO OBSERVATIONS";
  renderChart(state.rows);
  renderReadings(state.rows);
}

function renderUnavailable() {
  const city = state.cities.find((item) => item.slug === state.city);
  $("city-name").textContent = city?.name ?? state.city;
  $("latest-date").textContent = "Daily report unavailable";
  $("latest-pm25").textContent = "—";
  $("latest-pm10").textContent = "—";
  $("latest-aqi").textContent = "—";
  $("latest-hours").textContent = "—";
  $("coverage-fill").style.width = "0%";
  $("category-badge").textContent = "Data unavailable";
  $("category-badge").className = "category-badge tone-neutral";
  $("city-summary").dataset.tone = "neutral";
  $("chart-count").textContent = "0 READINGS";
  $("chart-subtitle").textContent = "Daily observations unavailable";
  $("table-range").textContent = "NO OBSERVATIONS";
  renderSummaryAccent([]);
  renderChart([]);
  renderReadings([]);
}

async function loadCityData() {
  $("error-banner").hidden = true;
  $("city-name").classList.add("loading-text");
  try {
    const response = await fetch(`/api/v1/cities/${encodeURIComponent(state.city)}/daily?days=${state.days}`);
    if (!response.ok) {
      const error = new Error(`Daily data request failed: ${response.status}`);
      error.status = response.status;
      throw error;
    }
    renderData(await response.json());
    setApiState(true);
  } catch (error) {
    renderUnavailable();
    const health = await fetch("/healthz").then((response) => response.ok).catch(() => false);
    setApiState(health);
    $("error-message").textContent = error.status === 503
      ? "The API is online, but its database is unavailable. Daily readings couldn't be loaded."
      : "Couldn’t load the latest air data.";
    $("error-banner").hidden = false;
    if (error.status !== 503) console.error(error);
  } finally {
    $("city-name").classList.remove("loading-text");
  }
}

async function selectCity(slug) {
  state.city = slug;
  document.querySelectorAll(".city-option").forEach((button) => {
    const selected = button.dataset.city === slug;
    button.setAttribute("aria-pressed", String(selected));
  });
  await loadCityData();
}

async function loadCities() {
  try {
    const [health, response] = await Promise.all([fetch("/healthz"), fetch("/api/v1/cities")]);
    if (!health.ok || !response.ok) throw new Error("API is unavailable");
    state.cities = await response.json();
    renderCities();
    if (!state.cities.some((city) => city.slug === state.city)) state.city = state.cities[0]?.slug;
    setApiState(true);
    await loadCityData();
  } catch (error) {
    const health = await fetch("/healthz").then((response) => response.ok).catch(() => false);
    setApiState(health);
    $("error-message").textContent = health
      ? "The API is online, but the city list couldn't be loaded."
      : "The API couldn't be reached. Try again in a moment.";
    $("error-banner").hidden = false;
    console.error(error);
  }
}

document.querySelectorAll("[data-days]").forEach((button) => {
  button.addEventListener("click", async () => {
    state.days = Number(button.dataset.days);
    document.querySelectorAll("[data-days]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
    await loadCityData();
  });
});

$("retry-button").addEventListener("click", loadCities);
loadCities();
