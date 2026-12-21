// Velox Download Manager — captura las descargas del navegador y las envía al programa.
// Si el programa no está abierto, el navegador descarga normalmente (nunca se pierde una descarga).

const APP_URL = "http://127.0.0.1:47320";
const NATIVE_HOST = "com.velox.downloadmanager";

async function isEnabled() {
  const { enabled } = await chrome.storage.local.get({ enabled: true });
  return enabled;
}

// Qué navegador es (para que Velox muestre dónde está conectada la extensión).
function browserId() {
  if (navigator.brave) return "brave";
  const brands = ((navigator.userAgentData && navigator.userAgentData.brands) || []).map((b) => b.brand);
  if (brands.some((b) => /Edge/i.test(b))) return "edge";
  if (brands.some((b) => /Opera/i.test(b)) || / OPR\//.test(navigator.userAgent)) return "opera";
  if (brands.some((b) => /Vivaldi/i.test(b))) return "vivaldi";
  if (/ Edg\//.test(navigator.userAgent)) return "edge";
  return "chrome";
}

async function pingApp() {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 1500);
  try {
    const q = "?b=" + browserId() + "&v=" + encodeURIComponent(chrome.runtime.getManifest().version) +
      "&id=" + chrome.runtime.id;
    const r = await fetch(APP_URL + "/ping" + q, { signal: ctrl.signal, cache: "no-store" });
    if (!r.ok) return null;
    const j = await r.json();
    return j && j.app === "VeloxDM" ? j : null;
  } catch (e) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

// Si Velox está cerrado, el navegador ejecuta VeloxHost (mensajería nativa), que lo abre.
function launchApp() {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendNativeMessage(NATIVE_HOST, { cmd: "launch" }, (resp) => {
        void chrome.runtime.lastError; // sin VeloxHost registrado: simplemente no se puede abrir
        resolve(!!(resp && resp.ok));
      });
    } catch (e) {
      resolve(false);
    }
  });
}

async function pingOrLaunch() {
  let cfg = await pingApp();
  if (cfg) return cfg;
  if (!(await launchApp())) return null;
  for (let i = 0; i < 10 && !cfg; i++) {
    cfg = await pingApp();
    if (!cfg) await new Promise((r) => setTimeout(r, 500));
  }
  return cfg;
}

// Cuando Velox se actualiza, los archivos de la extensión en disco también: se recarga sola una vez.
function newer(a, b) {
  const pa = String(a).split(".").map(Number), pb = String(b).split(".").map(Number);
  for (let i = 0; i < 3; i++) {
    if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0);
  }
  return false;
}
async function maybeReload(cfg) {
  if (!cfg || !cfg.ext_version || !newer(cfg.ext_version, chrome.runtime.getManifest().version)) return;
  const { reloadedFor } = await chrome.storage.local.get({ reloadedFor: "" });
  if (reloadedFor === cfg.ext_version) return; // ya se intentó: no entrar en bucle
  await chrome.storage.local.set({ reloadedFor: cfg.ext_version });
  chrome.runtime.reload();
}

async function sendToApp(payload) {
  try {
    const r = await fetch(APP_URL + "/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return r.ok;
  } catch (e) {
    return false;
  }
}

async function cookieHeader(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    return list.map((c) => `${c.name}=${c.value}`).join("; ");
  } catch (e) {
    return "";
  }
}

function extOf(name) {
  const base = (name || "").split(/[\\/]/).pop().split("?")[0];
  const i = base.lastIndexOf(".");
  return i > 0 ? base.slice(i + 1).toLowerCase() : "";
}

function nameFromUrl(url) {
  try {
    const p = new URL(url).pathname;
    return decodeURIComponent(p.split("/").pop() || "");
  } catch (e) {
    return "";
  }
}

function shouldCapture(cfg, url, filename, size) {
  if (!cfg.enabled) return false;
  if (cfg.min_size_kb && size > 0 && size < cfg.min_size_kb * 1024) return false;
  if (cfg.capture_all) return true;
  const ext = extOf(filename) || extOf(nameFromUrl(url));
  return !!ext && (cfg.extensions || []).includes(ext);
}

function notify(title, message) {
  try {
    chrome.notifications.create({
      type: "basic",
      iconUrl: "icons/icon128.png",
      title,
      message,
      priority: 0,
    });
  } catch (e) {}
}

// Decide si Velox se queda con la descarga. Devuelve true si la tomó (y la canceló en el navegador).
async function capture(item) {
  if (!(await isEnabled())) return false;
  if (item.byExtensionId && item.byExtensionId === chrome.runtime.id) return false; // reenviadas por nosotros
  if (item.state && item.state !== "in_progress") return false;
  const url = item.finalUrl || item.url;
  if (!/^https?:\/\//i.test(url)) return false; // blob:, data:, file: los maneja el navegador

  const cfg = await pingOrLaunch();
  if (!cfg) return false; // Velox no está y no se pudo abrir: dejar que el navegador descargue
  const filename = item.filename ? item.filename.split(/[\\/]/).pop() : "";
  const size = item.totalBytes > 0 ? item.totalBytes : item.fileSize || 0;
  if (!shouldCapture(cfg, url, filename, size)) return false;

  try {
    await chrome.downloads.cancel(item.id);
  } catch (e) {}
  try {
    await chrome.downloads.erase({ id: item.id }); // que no quede en la lista de descargas del navegador
  } catch (e) {}

  const payload = {
    url,
    filename,
    referrer: item.referrer || "",
    mime: item.mime || "",
    size,
    cookies: await cookieHeader(url),
    user_agent: navigator.userAgent,
    source: "browser",
  };
  const ok = await sendToApp(payload);
  if (!ok) {
    notify("Velox no respondió", "La descarga continúa en el navegador.");
    chrome.downloads.download({ url });
  }
  return true;
}

// Se captura ANTES de que el navegador elija nombre y carpeta: así no llega a abrir su ventana
// «Guardar como» (cuando está activado «Preguntar dónde guardar cada archivo») ni su barra de descargas.
chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  capture(item)
    .then((taken) => {
      if (!taken) suggest(); // no es para Velox: el navegador sigue como siempre
    })
    .catch(() => suggest());
  return true; // responderemos más tarde (suggest asíncrono)
});

// ---- Menú contextual: "Descargar con Velox"
function createMenus() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "velox-link",
      title: "Descargar enlace con Velox",
      contexts: ["link"],
    });
    chrome.contextMenus.create({
      id: "velox-media",
      title: "Descargar con Velox",
      contexts: ["image", "video", "audio"],
    });
  });
}
chrome.runtime.onInstalled.addListener(createMenus);
chrome.runtime.onStartup.addListener(createMenus);

// ---- Aviso periódico a Velox: así el programa sabe que la extensión está instalada y activa.
function setupHeartbeat() {
  chrome.alarms.create("velox-ping", { periodInMinutes: 1 });
  heartbeat();
}
async function heartbeat() {
  if (await isEnabled()) maybeReload(await pingApp());
}
chrome.runtime.onInstalled.addListener(setupHeartbeat);
chrome.runtime.onStartup.addListener(setupHeartbeat);
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "velox-ping") heartbeat();
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const url = info.menuItemId === "velox-link" ? info.linkUrl : info.srcUrl;
  if (!url || !/^https?:\/\//i.test(url)) {
    notify("Velox", "Este enlace no se puede descargar con Velox.");
    return;
  }
  const cfg = await pingOrLaunch();
  if (!cfg) {
    notify("Velox no está abierto", "Abre Velox Download Manager y vuelve a intentarlo.");
    return;
  }
  const ok = await sendToApp({
    url,
    filename: "",
    referrer: info.pageUrl || (tab && tab.url) || "",
    cookies: await cookieHeader(url),
    user_agent: navigator.userAgent,
    source: "menu",
  });
  if (!ok) notify("Velox", "No se pudo enviar la descarga.");
});
