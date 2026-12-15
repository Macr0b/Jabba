// Papiers › Frais kilométriques : les trajets du mois, au barème officiel (selon la puissance fiscale) ou à un
// prix au km. Départ et arrivée tapés : la distance est calculée sur les routes par OpenStreetMap, ou tapée
// à la main ; « aller-retour » la double. Chaque trajet calculé devient un trajet habituel, réutilisable d'un
// toucher. La fiche est à part (pas de TVA sur des km), ou avec les achats dans le même PDF.
// Données : services/expense_mileage.py.
//
// Sommaire :
//   partagé : showMileage()
//   interne : euros, vehicleHtml, tripFormHtml, placesHtml, tripsHtml, bindVehicle, bindTrips, render
import { bindCardRead, cardReadHtml } from "../components/card_read.js";
import { toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { loadingHtml } from "../core/tasks.js";
import { bindGenerate, expenseHeader, generateHtml } from "./papers_expenses.js";

const euros = (value) =>
  `${Number(value || 0)
    .toFixed(2)
    .replace(".", ",")} €`;

function vehicleHtml(settings, mileage) {
  const powers = [3, 4, 5, 6, 7]
    .map(
      (power) =>
        `<option value="${power}"${Number(settings.power) === power ? " selected" : ""}>${power === 3 ? t("3 CV et moins") : power === 7 ? t("7 CV et plus") : `${power} CV`}</option>`,
    )
    .join("");
  return t`<details class="card pad"${settings.vehicle || settings.plate ? "" : " open"}><summary><h2>Véhicule et calcul</h2></summary>
    <form id="mileage-vehicle" class="expense-grid">
      <label>Véhicule<input name="vehicle" value="${escapeHtml(settings.vehicle)}" placeholder="Marque et modèle"></label>
      <label>Immatriculation<input name="plate" value="${escapeHtml(settings.plate)}"></label>
      <label>Calcul<select name="mode"><option value="scale"${settings.mode === "scale" ? " selected" : ""}>Barème kilométrique officiel</option><option value="fixed"${settings.mode === "fixed" ? " selected" : ""}>Prix au km fixe</option></select></label>
      <label>Puissance fiscale (carte grise, P.6)<select name="power">${powers}</select></label>
      <label>Prix au km (si fixe)<input name="per_km" inputmode="decimal" value="${settings.per_km}"></label>
      <label class="checkbox"><input type="checkbox" name="electric"${settings.electric ? " checked" : ""}> Voiture électrique (+20 % au barème)</label>
      <div class="actions"><button class="btn" type="submit">Enregistrer</button>${cardReadHtml("vehicle")}</div></form>
    <p class="note">${escapeHtml(mileage.scale)}. Déjà compté cette année : ${mileage.year_km} km (le barème change de tranche à 5 000 puis 20 000 km).</p></details>`;
}

function tripFormHtml() {
  const today = new Date().toISOString().slice(0, 10);
  return t`<section class="card pad"><h2>Ajouter un trajet</h2>
    <form id="mileage-trip" class="expense-grid">
      <label>Date<input type="date" name="date" value="${today}" required></label>
      <label>Départ<input name="start" required placeholder="Ville ou adresse"></label>
      <label>Arrivée<input name="end" required placeholder="Ville ou adresse"></label>
      <label>Motif<input name="reason" placeholder="Achat, livraison, rendez-vous…"></label>
      <label>Distance en km<input name="km" inputmode="decimal" placeholder="vide : calculée"></label>
      <label class="checkbox"><input type="checkbox" name="round_trip" checked> Aller-retour</label>
      <div class="actions"><button class="btn btn-primary" type="submit">Ajouter</button></div></form>
    <p class="note">Sans distance, elle est calculée sur les routes par OpenStreetMap (le trajet devient un trajet habituel).</p></section>`;
}

function placesHtml(places) {
  if (!places.length) return "";
  return t`<section class="card pad"><h2>Trajets habituels</h2><div class="chips">${places
    .map(
      (place, index) =>
        `<button class="chip" type="button" data-place="${index}">${escapeHtml(place.start)} – ${escapeHtml(place.end)} <span class="note">${place.km} km</span></button>`,
    )
    .join("")}</div><p class="note">Un toucher remplit le trajet ; reste à choisir la date.</p></section>`;
}

function tripsHtml(mileage) {
  const rows = mileage.trips
    .map(
      (trip) =>
        `<tr><td>${escapeHtml(trip.date)}</td><td>${escapeHtml(trip.start)} – ${escapeHtml(trip.end)}${trip.round_trip ? t(" (aller-retour)") : ""}</td><td>${escapeHtml(trip.reason)}</td><td>${trip.km}</td><td>${euros(trip.amount)}</td>
        <td><button class="btn btn-small" type="button" data-trip-remove="${escapeHtml(trip.id)}" aria-label="${escapeHtml(t("Retirer le trajet"))}">×</button></td></tr>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Trajets de la fiche en cours</h2>${
    rows
      ? t`<table class="expense-lines mileage-trips"><thead><tr><th>Date</th><th>Trajet</th><th>Motif</th><th>Km</th><th>Montant</th><th></th></tr></thead><tbody>${rows}</tbody></table>`
      : t`<p class="note">Pas encore de trajet.</p>`
  }<p class="expense-totals">${mileage.km} km · <strong>${euros(mileage.total)}</strong></p></section>`;
}

function bindVehicle() {
  const form = $("#mileage-vehicle");
  bindCardRead(form, "vehicle", (read) => {
    const car = [read.brand, read.model].filter(Boolean).join(" ");
    if (car) form.vehicle.value = car;
    if (read.plate) form.plate.value = read.plate;
    if (read.power) form.power.value = String(Math.max(3, Math.min(read.power, 7))); // barème : de 3 à 7 CV
    if (read.electric !== null) form.electric.checked = read.electric;
    form.closest("details").open = true;
  });
  form.onsubmit = async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    const values = Object.fromEntries(form);
    values.electric = form.has("electric");
    values.power = Number(values.power);
    values.per_km = Number(String(values.per_km).replace(",", ".")) || 0;
    try {
      await api("/api/expenses/settings", { method: "PUT", json: values });
      showMileage();
    } catch (error) {
      toast(error.message, true);
    }
  };
}

function bindTrips(state) {
  const form = $("#mileage-trip");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    values.round_trip = form.elements.namedItem("round_trip").checked;
    values.km = Number(String(values.km || "").replace(",", ".")) || 0;
    if (!values.km) toast(t("Calcul de la distance…"));
    try {
      await api("/api/expenses/trips", { method: "POST", json: values });
      showMileage();
    } catch (error) {
      toast(error.message, true);
    }
  };
  content.querySelectorAll("[data-place]").forEach((button) => {
    button.onclick = () => {
      const place = state.places[Number(button.dataset.place)];
      form.elements.namedItem("start").value = place.start;
      form.elements.namedItem("end").value = place.end;
      form.elements.namedItem("km").value = place.km;
      form.elements.namedItem("reason").focus();
    };
  });
  content.querySelectorAll("[data-trip-remove]").forEach((button) => {
    button.onclick = async () => {
      await api(`/api/expenses/trips/${encodeURIComponent(button.dataset.tripRemove)}`, { method: "DELETE" });
      showMileage();
    };
  });
}

function render(state) {
  content.innerHTML =
    expenseHeader("km") +
    `<div id="mileage-page">${vehicleHtml(state.settings, state.mileage)}${tripFormHtml()}${placesHtml(state.places)}${tripsHtml(state.mileage)}${generateHtml(state)}</div>`;
  bindVehicle();
  bindTrips(state);
  bindGenerate(state, showMileage);
}

export async function showMileage() {
  if (!$("#mileage-page")) content.innerHTML = expenseHeader("km") + loadingHtml(3);
  render(await api("/api/expenses"));
}
