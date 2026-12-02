// « Un outil à toi » (super admin) : poser n'importe quelle appli Docker depuis l'Établi, par son fichier
// compose — ce que Dockge permettait, avec les garde-fous de Jabba : rien qui donne la main sur tout le
// serveur, vérification avant de lancer, rien ne reste si ça échoue. Serveur : services/custom_tools.py.
//
// Sommaire :
//   partagé : customToolHtml(), bindCustomTool(reload)
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $ } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { followTask } from "../core/tasks.js";

export function customToolHtml() {
  if (state.admin?.rank !== "super") return "";
  return t`<details class="card pad custom-tool"><summary><strong>Un outil à toi</strong> <span class="note">(une appli Docker qui n'est pas dans la liste)</span></summary>
      <form class="workshop-form" id="custom-tool-form">
        <label class="field"><span>Nom du dossier</span><input name="name" required pattern="[a-z0-9][a-z0-9_-]{0,39}" maxlength="40" placeholder="home-assistant"></label>
        <label class="field"><span>Titre de la carte</span><input name="title" maxlength="80" placeholder="Home Assistant"></label>
        <label class="field"><span>À quoi il sert</span><input name="role" maxlength="200" placeholder="La domotique de la maison"></label>
        <label class="field large"><span>compose.yaml (copié de la page de l'appli)</span><textarea name="compose" rows="12" required spellcheck="false" placeholder="services:&#10;  mon-appli:&#10;    image: …&#10;    ports:&#10;      - 127.0.0.1:8123:8123"></textarea></label>
        <label class="field large"><span>.env (facultatif)</span><textarea name="env" rows="4" spellcheck="false"></textarea></label>
        <p class="note large">Il est posé dans /opt/stacks/ et a ensuite sa carte comme les autres (journaux, configuration, mise à jour). Jabba refuse ce qui donnerait la main sur tout le serveur (privileged, la prise de Docker, les dossiers système) et vérifie le fichier avant de lancer ; si ça échoue, rien ne reste installé. Conseil : n'ouvre ses ports que sur le serveur (127.0.0.1:port).</p>
        <div class="actions"><button class="btn btn-primary" type="submit">Vérifier et installer</button></div>
      </form></details>`;
}

export function bindCustomTool(reload) {
  const form = $("#custom-tool-form");
  if (!form) return;
  form.onsubmit = async (event) => {
    event.preventDefault();
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    try {
      const task = await api("/api/workbench/custom", { method: "POST", json: Object.fromEntries(new FormData(form)) });
      await followTask(task);
      toast(t("Outil installé"));
      reload();
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  };
}
