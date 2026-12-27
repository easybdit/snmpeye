// Tiny translation helper. Strings live in locales/<code>.json.
// To add a language: copy locales/en.json, translate the values, add the code to LANGS.
(function () {
  "use strict";
  const LANGS = { en: "English", bn: "বাংলা" };
  const cache = {};
  let current = "en";
  let table = {};

  function pick() {
    const saved = localStorage.getItem("snmpeye.lang");
    if (saved && LANGS[saved]) return saved;
    const browser = (navigator.language || "en").slice(0, 2);
    return LANGS[browser] ? browser : "en";
  }

  async function load(code) {
    if (!cache[code]) {
      const res = await fetch("locales/" + code + ".json", { cache: "no-cache" });
      if (!res.ok) throw new Error("locale " + code + " not found");
      cache[code] = await res.json();
    }
    return cache[code];
  }

  function t(key, params) {
    let text = table[key] ?? cache.en?.[key] ?? key;
    if (params) {
      for (const [k, v] of Object.entries(params)) text = text.replaceAll("{" + k + "}", String(v));
    }
    return text;
  }

  function apply(root) {
    (root || document).querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    document.documentElement.lang = current;
  }

  async function setLanguage(code) {
    if (!LANGS[code]) return;
    await load("en");
    table = await load(code);
    current = code;
    localStorage.setItem("snmpeye.lang", code);
    apply();
    window.dispatchEvent(new CustomEvent("snmpeye:lang", { detail: code }));
  }

  window.SNMPEYE_I18N = { t, apply, setLanguage, LANGS, pick, get current() { return current; } };
  window.SNMPEYE_I18N.ready = (async () => { await setLanguage(pick()); })();
})();
