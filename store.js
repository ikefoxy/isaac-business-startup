"use strict";
(async () => {
  let items = [];
  let demo = true;
  try {
    const response = await fetch("/api/catalog?limit=6");
    if (!response.ok) throw Error("static");
    items = (await response.json()).items;
    const config = await fetch("/api/config").then((r) => r.json());
    demo = config.demo;
    document.querySelector("#store-status").textContent = config.demo
      ? "Student demo · Sample devices, prices and rewards. No real payments or pickup."
      : "Provo student pickup · Reserve online and pay at collection.";
  } catch {
    try {
      const response = await fetch("catalog-data.json");
      if (!response.ok) throw Error("load");
      items = (await response.json())
        .sort((a, b) => a.price - b.price)
        .slice(0, 6);
      document.querySelector("#store-status").textContent =
        "Student demo · Sample devices. Sign-in and reservations require the local ByteBack server.";
    } catch {
      document.querySelector("#recommended-products").innerHTML =
        '<p class="collection-empty">Devices could not load. Please refresh to try again.</p>';
      return;
    }
  }
  document.querySelector("#recommended-products").innerHTML =
    items.map((p) => window.ByteBackShop.card(p)).join("") ||
    '<p class="collection-empty">No devices are available right now.</p>';
  document.querySelector("#recommend-count").textContent =
    `${items.length}${demo ? " sample" : ""} devices shown · Local pickup in Provo`;
})();
