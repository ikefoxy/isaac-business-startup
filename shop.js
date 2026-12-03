"use strict";
window.ByteBackShop = (() => {
  const esc = (v = "") =>
    String(v).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const options = {
    brand: ["Apple", "Dell", "Lenovo", "HP", "ASUS", "Acer", "Microsoft"],
    os: ["macOS", "Windows", "Linux", "iPadOS"],
    type: ["Laptop", "Tablet"],
    ram: ["3", "8", "16"],
    storage: ["32", "128", "256", "512"],
    cpu: ["Intel", "AMD", "Apple silicon"],
    gpu: ["Intel", "AMD", "NVIDIA", "Apple"],
  };
  const labels = {
    brand: "Brand",
    os: "Operating system",
    type: "Device type",
    ram: "RAM",
    storage: "Storage",
    budget: "Maximum price",
    cpu: "Processor",
    gpu: "Graphics",
    q: "Search",
    item: "Device",
  };
  const icon = (type = "Laptop") =>
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">${type === "Tablet" ? '<rect x="5" y="2" width="14" height="20" rx="2"/><path d="M11 18h2"/>' : type === "pin" ? '<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="9" r="2"/>' : type === "filter" ? '<path d="M4 6h16M7 12h10M10 18h4"/><circle cx="8" cy="6" r="2" fill="currentColor"/><circle cx="16" cy="12" r="2" fill="currentColor"/>' : '<rect x="4" y="3" width="16" height="13" rx="2"/><path d="m4 16-2 4h20l-2-4M9 20h6"/>'}</svg>`;
  const deviceType = (p) =>
    p.type || (/ipad|tablet/i.test(p.name) ? "Tablet" : "Unknown");
  const memory = (value, suffix) =>
    Number(value) > 0 ? `${esc(value)} GB ${suffix}` : `${suffix} unknown`;
  function specs(p) {
    return `<dl class="device-spec-list"><div><dt>Device</dt><dd>${esc(deviceType(p))}</dd></div><div><dt>OS</dt><dd>${esc(p.os || "Unknown")}</dd></div><div><dt>RAM</dt><dd>${memory(p.ram, "RAM")}</dd></div><div><dt>Storage</dt><dd>${memory(p.storage, "storage")}</dd></div></dl>`;
  }
  function card(p, { reserve = false } = {}) {
    const href = `app.html?device=${encodeURIComponent(p.id)}#catalog`;
    const details = reserve ? `data-product-details="${esc(p.id)}"` : "";
    return `<article class="product-card" data-product="${esc(p.id)}"><a class="product-image" href="${href}" ${details} aria-label="View ${esc(p.name)}">${p.photo ? `<img src="${esc(p.photo)}" alt="${esc(p.name)} — reference photograph" loading="lazy" width="600" height="420">` : '<span class="no-product-photo">Photo unknown</span>'}<span class="product-badge">${icon(deviceType(p))}${esc(deviceType(p))}</span></a><div class="product-body"><p class="product-brand">${esc(p.brand || "Brand unknown")}</p><h3><a href="${href}" ${details}>${esc(p.name)}</a></h3>${specs(p)}${p.student_note ? `<blockquote class="donor-note">“${esc(p.student_note)}”<cite>${esc(p.donor_name)}</cite></blockquote>` : ""}<p class="device-pickup">${icon("pin")}Provo, Utah · Local pickup</p><div class="product-buy"><div><span class="product-price">${Number(p.price) ? "$" + p.price : "Free"}</span><span class="price-caption">at pickup</span></div><a class="button button-outline" href="${href}" ${details}>View device</a></div></div></article>`;
  }
  function inspectionDetails(p) {
    const i = p.inspection || {};
    const measured = Number.isInteger(i.battery_health);
    return `<dl class="inspection-grid"><div><dt>Battery health</dt><dd>${measured ? `${i.battery_health}% of design capacity` : esc(i.battery_status ? `Unknown / ${i.battery_status}` : "Unknown / not measured")}</dd></div><div><dt>Condition</dt><dd>${esc(i.condition || "Unknown / not recorded")}</dd></div><div><dt>Charger & accessories</dt><dd>${esc(i.accessories || "Unknown / ask before reserving")}</dd></div><div><dt>Inspection notes</dt><dd>${esc(i.notes || "Unknown / not recorded")}</dd></div></dl>`;
  }
  function filters(params = new URLSearchParams()) {
    const select = (key) =>
      `<label for="filter-${key}">${labels[key]}<select data-shop-filter="${key}" id="filter-${key}"><option value="">Any ${key === "ram" ? "RAM" : labels[key].toLowerCase()}</option>${options[key].map((v) => `<option value="${esc(v)}" ${params.get(key) === String(v) ? "selected" : ""}>${esc(v)}${["ram", "storage"].includes(key) ? " GB" : ""}</option>`).join("")}${params.get(key) && !options[key].includes(params.get(key)) ? `<option selected value="${esc(params.get(key))}">${esc(params.get(key))}</option>` : ""}</select></label>`;
    return `<form class="catalog-search" id="catalog-search-form"><label class="sr-only" for="catalog-search">Search devices</label><input id="catalog-search" type="search" value="${esc(params.get("q") || "")}" placeholder="Search model, brand or specifications"><button class="button" type="submit">Search</button></form><div class="catalog-toolbar"><button type="button" id="open-filters" class="button button-outline">${icon("filter")}Filters<span id="mobile-filter-count"></span></button><span id="result-count" role="status">Loading devices…</span><label class="sort-label" for="catalog-sort">Sort by<select id="catalog-sort"><option value="default">Recommended</option><option value="low">Price: low to high</option><option value="high">Price: high to low</option><option value="ram">Most RAM</option></select></label></div><div id="active-filters" class="active-filters" aria-label="Active filters"></div><div class="catalog-layout"><aside id="filter-home" aria-label="Catalog filters"><section id="catalog-filter-panel"><div class="filter-title"><h2>Filter devices</h2><button class="text-button" type="button" id="clear-filters">Clear all</button></div><label for="filter-budget">Maximum price<select data-shop-filter="budget" id="filter-budget"><option value="">Any price</option>${[100, 200, 300, 500].map((n) => `<option value="${n}" ${Number(params.get("budget")) === n ? "selected" : ""}>$${n} or less</option>`).join("")}</select></label>${["type", "os", "brand", "ram", "storage"].map(select).join("")}<details class="extra-filters" ${params.get("cpu") || params.get("gpu") ? "open" : ""}><summary>Processor & graphics</summary>${select("cpu")}${select("gpu")}</details></section></aside><div class="catalog-main"><div id="catalog-results" class="catalog-grid" aria-busy="true"></div><nav class="catalog-pagination" aria-label="Catalog pages"><button type="button" id="catalog-prev" class="button button-outline" disabled>Previous</button><span id="catalog-page-status" role="status">Loading devices…</span><button type="button" id="catalog-next" class="button button-outline" disabled>Next</button></nav><a class="catalog-credits" href="image-credits.html">Photo credits</a></div></div><dialog id="filter-drawer" aria-labelledby="drawer-title"><div class="drawer-heading"><h2 id="drawer-title">Find your fit</h2><button id="close-filters" class="icon-button" type="button" aria-label="Close filters">×</button></div><div id="drawer-fields"></div><button type="button" id="apply-filters" class="button">Show results</button></dialog>`;
  }
  function filter(items, f) {
    const q = (f.q || "").toLowerCase().trim();
    return items.filter(
      (p) =>
        (!q ||
          [p.name, p.specs, p.brand, p.os, p.cpu, p.gpu, deviceType(p)]
            .join(" ")
            .toLowerCase()
            .includes(q)) &&
        ["brand", "os", "cpu", "gpu", "type", "ram", "storage"].every(
          (k) =>
            !f[k] ||
            String(k === "type" ? deviceType(p) : p[k]) === String(f[k]),
        ) &&
        (!f.budget || p.price <= Number(f.budget)) &&
        (!f.item || p.id === f.item),
    );
  }
  function facets(items, selected = {}) {
    const result = {};
    for (const field of [
      "brand",
      "os",
      "cpu",
      "gpu",
      "type",
      "ram",
      "storage",
      "budget",
    ]) {
      const others = { ...selected };
      delete others[field];
      const compatible = filter(items, others);
      result[field] =
        field === "budget"
          ? [100, 200, 300, 500].filter((limit) =>
              compatible.some((item) => item.price <= limit),
            )
          : [
              ...new Set(
                compatible
                  .map((item) =>
                    field === "type" ? deviceType(item) : item[field],
                  )
                  .filter(Boolean)
                  .map(String),
              ),
            ];
    }
    return result;
  }
  return {
    esc,
    card,
    filters,
    filter,
    options,
    inspectionDetails,
    facets,
    deviceType,
    specs,
    labels,
    icon,
  };
})();
