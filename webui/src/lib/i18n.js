import { ref, computed } from "vue";
import en from "../locales/en.json";
import bn from "../locales/bn.json";

const tables = { en, bn };
const saved = localStorage.getItem("snmpeye.lang");
const browser = (navigator.language || "en").slice(0, 2);
export const lang = ref(saved && tables[saved] ? saved : tables[browser] ? browser : "en");

export function setLang(code) {
  if (!tables[code]) return;
  lang.value = code;
  localStorage.setItem("snmpeye.lang", code);
  document.documentElement.lang = code;
}

// t("key", { n: 3 }) returns the translation in the chosen language, falling back to English.
export function t(key, params) {
  const table = tables[lang.value] || en;
  let text = table[key] ?? en[key] ?? key;
  if (params) {
    for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, String(v));
  }
  return text;
}

export const languages = computed(() => ({ en: "English", bn: "বাংলা" }));
