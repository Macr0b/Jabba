// Papiers : remplir et signer un document (#/papiers?signer=<id>), comme les applis de signature. On
// choisit un outil (texte, coche, date, signature), on touche la page à l'endroit voulu, on ajuste (glisser
// par ⠿, A− / A+, ×), puis « Enregistrer une copie signée » : le serveur pose tout sur les pages
// (services/papers_sign.py) et la copie entre dans Papiers à côté de l'original, qui ne bouge pas.
// Positions et tailles en fraction de la page : identiques à l'écran et dans le PDF. Un formulaire PDF arrive
// avec ses cases déjà prêtes (services/papers_forms.py) : on tape dedans, on coche d'un toucher, et ta signature
// gardée se cale d'un toucher dans les cases de signature (« Signer dans les cases » pour toutes d'un coup) ;
// le paraphe se pose comme la signature, ou en bas de chaque page d'un coup (« Parapher toutes les pages »).
//
// Sommaire :
//   partagé : showSigner(id)
//   interne : state, TOOLS, today, itemHtml, signerHtml, redraw, place, fillSlot, myMark, initialAllPages, bindItem, drag, bindSigner, formItems, save
import { toast } from "../components/dialogs.js";
import { drawSignature, signatureSvg } from "../components/sign_pad.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

const state = {
  doc: null,
  pages: 0,
  items: [],
  tool: "text",
  selected: null,
  signature: null,
  initials: null,
  next: 1,
};

const TOOLS = () => ({
  text: t("Texte"),
  check: t("✓ Coche"),
  date: t("📅 Date"),
  signature: t("✍️ Signature"),
  initials: t("✒️ Paraphe"),
});

const today = () => new Date().toLocaleDateString("fr-FR");

function itemHtml(item) {
  const selected = item.id === state.selected;
  const style = `left:${item.x * 100}%;top:${item.y * 100}%`;
  const width = item.boxWidth ? `;width:${item.boxWidth * 100}cqw` : "";
  const label = item.name ? escapeHtml(item.name) : escapeHtml(t("Texte posé"));
  if (item.kind === "slot")
    return `<div class="sign-item sign-field" data-item="${item.id}" style="${style}"><button class="sign-slot" type="button" style="width:${item.boxWidth * 100}cqw;height:${item.boxHeight * 100}cqh">${escapeHtml(item.mark === "initials" ? t("✒️ Paraphe ici") : t("✍️ Signer ici"))}</button></div>`;
  const body =
    item.kind === "signature"
      ? signatureSvg(item, ` style="width:${item.width * 100}cqw"`)
      : item.kind === "check"
        ? `<span class="sign-check${item.off ? " off" : ""}" style="font-size:${item.size * 100}cqh" role="checkbox" aria-checked="${!item.off}" aria-label="${label}">✓</span>`
        : `<input class="sign-text" style="font-size:${item.size * 100}cqh${width}" value="${escapeHtml(item.text)}" size="${Math.max(4, item.text.length + 1)}" aria-label="${label}">`;
  const tools = selected
    ? `<span class="sign-item-tools"><button class="btn btn-small" type="button" data-grip aria-label="${escapeHtml(t("Déplacer"))}">⠿</button>
        <button class="btn btn-small" type="button" data-smaller aria-label="${escapeHtml(t("Plus petit"))}">A−</button>
        <button class="btn btn-small" type="button" data-bigger aria-label="${escapeHtml(t("Plus grand"))}">A+</button>
        <button class="btn btn-small" type="button" data-delete aria-label="${escapeHtml(t("Retirer"))}">×</button></span>`
    : "";
  const field = item.field ? " sign-field" : "";
  return `<div class="sign-item${field}${selected ? " selected" : ""}" data-item="${item.id}" style="${style}">${body}${tools}</div>`;
}

function signerHtml() {
  const doc = state.doc;
  const slots = state.items.filter((item) => item.kind === "slot").length;
  const chips = Object.entries(TOOLS())
    .map(
      ([tool, label]) =>
        `<button class="stock-chip" type="button" data-tool="${tool}" aria-pressed="${state.tool === tool}">${escapeHtml(label)}</button>`,
    )
    .join("");
  const pages = Array.from(
    { length: state.pages },
    (_, index) => `<div class="sign-page" data-page="${index + 1}">
        <img src="/api/papers/${encodeURIComponent(doc.id)}/page/${index + 1}" alt="${escapeHtml(t`Page ${index + 1}`)}">
        <div class="sign-layer"></div></div>`,
  ).join("");
  return t`<a hidden data-parent href="#/papiers?doc=${encodeURIComponent(doc.id)}">${escapeHtml(doc.title)}</a>
    <div class="header"><div><h1>Remplir et signer</h1><p class="subtitle">${escapeHtml(doc.title)}</p></div></div>
    <div class="sign-toolbar card pad"><div class="stock-chips" role="group" aria-label="${escapeHtml(t("Outil"))}">${chips}</div>
      <p class="note">Choisis, puis touche la page à l'endroit voulu. ${state.signature ? `<button class="link" type="button" id="sign-redo">${t("Changer ma signature")}</button>` : ""}</p>
      <div class="actions">${slots ? t`<button class="btn btn-primary" type="button" id="sign-slots">✍️ Signer dans les cases (${slots})</button>` : ""}
        <button class="btn" type="button" id="sign-initial-all">✒️ Parapher toutes les pages</button></div></div>
    <div class="sign-pages">${pages}</div>
    <div class="actions sign-finish"><button class="btn btn-primary" type="button" id="sign-save">Enregistrer une copie signée</button>
      <a class="btn" href="#/papiers?doc=${encodeURIComponent(doc.id)}">Annuler</a></div>`;
}

/** Redessine les éléments posés (pas les pages : elles restent chargées). */
function redraw() {
  content.querySelectorAll(".sign-page").forEach((sheet) => {
    const number = Number(sheet.dataset.page);
    const layer = sheet.querySelector(".sign-layer");
    layer.innerHTML = state.items
      .filter((item) => item.page === number)
      .map(itemHtml)
      .join("");
    layer.querySelectorAll("[data-item]").forEach(bindItem);
  });
}

/** Une case de signature : ta signature gardée, calée dedans (aussi large que possible, sans dépasser). */
async function fillSlot(item) {
  const signature = await myMark(item.mark || "signature");
  if (!signature) return;
  const image = content.querySelector(`.sign-page[data-page="${item.page}"] img`);
  const aspect = image && image.naturalHeight ? image.naturalWidth / image.naturalHeight : 0.707;
  const width = Math.min(item.boxWidth, (item.boxHeight * signature.ratio) / aspect);
  const height = (width * aspect) / signature.ratio;
  Object.assign(item, {
    kind: "signature",
    ratio: signature.ratio,
    strokes: signature.strokes,
    width,
    x: item.x + (item.boxWidth - width) / 2,
    y: item.y + (item.boxHeight - height) / 2,
  });
  redraw();
}

/** La signature (ou le paraphe) gardée ; dessinée sur le moment si elle n'existe pas encore (ou si `fresh`). */
async function myMark(mark = "signature", fresh = false) {
  if (state[mark] && !fresh) return state[mark];
  const drawn = await drawSignature(mark);
  if (!drawn) return null;
  state[mark] = (await api("/api/papers/signature", { method: "PUT", json: { signature: drawn, mark } })).signature;
  return state[mark];
}

/** Le paraphe en bas à droite de chaque page (chacun se déplace ou se retire ensuite, comme le reste). */
async function initialAllPages() {
  const initials = await myMark("initials");
  if (!initials) return;
  for (let page = 1; page <= state.pages; page++)
    state.items.push({
      id: state.next++,
      page,
      kind: "signature",
      x: 0.86,
      y: 0.92,
      width: 0.08,
      ratio: initials.ratio,
      strokes: initials.strokes,
    });
  redraw();
}

/** Un toucher sur la page avec l'outil choisi : l'élément y est posé, et choisi. */
async function place(sheet, event) {
  const box = sheet.getBoundingClientRect();
  const x = Math.min(0.95, Math.max(0, (event.clientX - box.left) / box.width));
  const y = Math.min(0.97, Math.max(0, (event.clientY - box.top) / box.height));
  const item = { id: state.next++, page: Number(sheet.dataset.page), x, y, kind: state.tool };
  if (state.tool === "signature" || state.tool === "initials") {
    const signature = await myMark(state.tool);
    if (!signature) return;
    const width = state.tool === "initials" ? 0.08 : 0.3;
    Object.assign(item, { kind: "signature", width, ratio: signature.ratio, strokes: signature.strokes });
    item.x = Math.min(item.x, 1 - width);
  } else if (state.tool === "check") item.size = 0.025;
  else Object.assign(item, { kind: "text", size: 0.016, text: state.tool === "date" ? today() : "" });
  state.items.push(item);
  state.selected = item.id;
  redraw();
  content.querySelector(`[data-item="${item.id}"] input`)?.focus();
}

/** Glisser un élément par sa poignée (ou par lui-même pour une coche ou une signature). */
function drag(handle, element, item) {
  handle.onpointerdown = (event) => {
    if (event.target.closest("input, [data-smaller], [data-bigger], [data-delete]")) return;
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    const layer = element.parentElement.getBoundingClientRect();
    const start = [event.clientX, event.clientY, item.x, item.y];
    handle.onpointermove = (move) => {
      item.x = Math.min(0.98, Math.max(0, start[2] + (move.clientX - start[0]) / layer.width));
      item.y = Math.min(0.98, Math.max(0, start[3] + (move.clientY - start[1]) / layer.height));
      element.style.left = `${item.x * 100}%`;
      element.style.top = `${item.y * 100}%`;
    };
    handle.onpointerup = () => (handle.onpointermove = null);
  };
}

function bindItem(element) {
  const item = state.items.find((entry) => entry.id === Number(element.dataset.item));
  element.onclick = (event) => {
    event.stopPropagation(); // pas un nouveau toucher sur la page
    if (item.kind === "slot") return fillSlot(item).catch(showError);
    if (item.kind === "check" && item.field && !event.target.closest("button")) {
      item.off = !item.off; // une case du formulaire : un toucher la coche ou la décoche
      return redraw();
    }
    if (state.selected !== item.id) {
      state.selected = item.id;
      redraw();
    }
  };
  const input = element.querySelector("input");
  if (input) input.oninput = () => ((item.text = input.value), (input.size = Math.max(4, input.value.length + 1)));
  drag(element.querySelector("[data-grip]") || element, element, item);
  const resize = (factor) => {
    if (item.kind === "signature") item.width = Math.min(0.9, Math.max(0.05, item.width * factor));
    else item.size = Math.min(0.15, Math.max(0.008, item.size * factor));
    redraw();
  };
  element.querySelector("[data-smaller]")?.addEventListener("click", () => resize(0.85));
  element.querySelector("[data-bigger]")?.addEventListener("click", () => resize(1.18));
  element.querySelector("[data-delete]")?.addEventListener("click", () => {
    state.items = state.items.filter((entry) => entry !== item);
    redraw();
  });
}

/** Les cases d'un formulaire PDF, prêtes à remplir : on tape dans les cases de texte, on touche les cases à cocher. */
function formItems(fields) {
  return fields.map((field) => {
    const item = { id: state.next++, page: field.page, x: field.x, y: field.y, field: true, name: field.name };
    if (field.kind === "check") return { ...item, kind: "check", off: true, size: Math.min(0.03, field.height) };
    if (field.kind === "signature" || field.kind === "initials") {
      const mark = field.kind;
      return { ...item, kind: "slot", mark, boxWidth: field.width, boxHeight: Math.max(field.height, 0.02) };
    }
    const size = Math.min(0.02, Math.max(0.008, field.height * 0.7));
    const top = field.y + Math.max(0, (field.height - size) / 2);
    return { ...item, kind: "text", text: "", size, y: top, x: field.x + 0.003, boxWidth: field.width };
  });
}

async function save(button) {
  const items = state.items
    .filter((item) => item.kind !== "slot" && (item.kind !== "text" || item.text.trim()) && !item.off)
    .map(({ kind, page, x, y, size, text, width, ratio, strokes }) => ({
      kind,
      page,
      x,
      y,
      size,
      text,
      width,
      ratio,
      strokes,
    }));
  if (!items.length) return toast(t("Pose d'abord du texte, une coche ou ta signature."), true);
  button.disabled = true;
  button.textContent = t("Signature en cours…");
  try {
    const signed = await api(`/api/papers/${encodeURIComponent(state.doc.id)}/sign`, {
      method: "POST",
      json: { items },
    });
    toast(t("Copie signée enregistrée dans Papiers"));
    location.hash = `#/papiers?doc=${encodeURIComponent(signed.id)}`;
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
    button.textContent = t("Enregistrer une copie signée");
  }
}

function bindSigner() {
  content.querySelectorAll("[data-tool]").forEach((chip) => {
    chip.onclick = () => {
      state.tool = chip.dataset.tool;
      content.querySelectorAll("[data-tool]").forEach((other) => other.setAttribute("aria-pressed", other === chip));
    };
  });
  content.querySelectorAll(".sign-page").forEach((sheet) => {
    sheet.onclick = (event) => {
      if (event.target.closest("[data-item]")) return;
      if (state.selected !== null) {
        state.selected = null; // un toucher à côté : on lâche l'élément choisi
        return redraw();
      }
      place(sheet, event).catch(showError);
    };
  });
  const slots = $("#sign-slots");
  if (slots)
    slots.onclick = async () => {
      for (const item of state.items.filter((entry) => entry.kind === "slot")) await fillSlot(item);
      content.querySelector("#sign-slots")?.remove();
    };
  const redo = $("#sign-redo");
  if (redo) redo.onclick = () => myMark("signature", true).catch(showError);
  $("#sign-initial-all").onclick = () => initialAllPages().catch(showError);
  $("#sign-save").onclick = (event) => save(event.target);
}

export async function showSigner(id) {
  const [doc, count, saved, form] = await Promise.all([
    api("/api/papers/" + encodeURIComponent(id)),
    api(`/api/papers/${encodeURIComponent(id)}/pages`),
    api("/api/papers/signature"),
    api(`/api/papers/${encodeURIComponent(id)}/fields`).catch(() => ({ fields: [] })),
  ]);
  Object.assign(state, {
    doc,
    pages: count.pages,
    items: [],
    tool: "text",
    selected: null,
    signature: saved.signature,
    initials: saved.initials,
  });
  state.items = formItems(form.fields);
  content.innerHTML = signerHtml();
  bindSigner();
  redraw();
}
