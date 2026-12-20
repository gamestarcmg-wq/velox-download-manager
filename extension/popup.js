const APP_URL = "http://127.0.0.1:47320";
const box = document.getElementById("status");
const text = document.getElementById("statusText");
const hint = document.getElementById("hint");
const toggle = document.getElementById("enabled");

chrome.storage.local.get({ enabled: true }).then(({ enabled }) => {
  toggle.checked = enabled;
});
toggle.addEventListener("change", () => chrome.storage.local.set({ enabled: toggle.checked }));

(async () => {
  try {
    const r = await fetch(APP_URL + "/ping", { cache: "no-store" });
    const j = await r.json();
    if (j.app !== "VeloxDM") throw new Error();
    box.className = "status ok";
    text.textContent = "Conectado con Velox " + j.version;
    hint.textContent = j.enabled
      ? "Las descargas se enviarán a Velox."
      : "La captura está desactivada en las Opciones de Velox.";
  } catch (e) {
    box.className = "status bad";
    text.textContent = "Velox está cerrado";
    hint.textContent = "Se abrirá solo al hacer clic en una descarga. Si no puede abrirse, el navegador descargará normalmente.";
  }
})();
