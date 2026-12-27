import { ref, computed } from "vue";

// Hash routes: #/ (overview), #/devices, #/devices/new, #/devices/<name>, #/device/<name>, #/host/<name>, #/map, #/reports, #/events
function parse(hash) {
  const h = (hash || "#/").replace(/^#/, "");
  if (h === "/devices") return { page: "devices" };
  if (h === "/devices/new") return { page: "devices", creating: true };
  if (h.startsWith("/devices/")) return { page: "devices", name: decodeURIComponent(h.slice(9)) };
  if (h.startsWith("/device/")) return { page: "device", name: decodeURIComponent(h.slice(8)) };
  if (h.startsWith("/host/")) return { page: "host", name: decodeURIComponent(h.slice(6)) };
  if (["/map", "/reports", "/events"].includes(h)) return { page: h.slice(1) };
  return { page: "overview" };
}

export const hash = ref(location.hash);
window.addEventListener("hashchange", () => { hash.value = location.hash; });
export const route = computed(() => parse(hash.value));
export const go = (path) => { location.hash = path; };
