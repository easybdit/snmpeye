import { reactive } from "vue";
import { get } from "./api.js";

// One shared state for the whole app. Refreshed on a timer and after each change.
export const store = reactive({
  setup: null,          // { needs_setup, database, signed_in }
  status: null,         // /api/v1/status (checks, counts)
  targets: [],
  agents: [],
  alerts: { active: [], history: [] },
  signedIn: false,
  loginRequired: false, // the server refuses every read without a sign-in
  user: "",
  role: "",             // "admin" or "viewer" when signed in
  error: "",
  updatedAt: 0,
  recoveryCode: null,   // shown once after setup or reset
  newAgentToken: null,  // shown once after an agent is created
  templateNames: [],
});

// The name of an interface ("ether1"), or its number when the device gives no name.
export function ifName(target, index) {
  const found = store.targets.find((x) => x.name === target);
  return (found && found.if_names && found.if_names[index]) || `ifIndex ${index}`;
}

export async function refresh() {
  try {
    store.setup = await get("/api/v1/setup");
    store.signedIn = !!store.setup.signed_in;
    store.role = store.setup.role || "";
    store.user = store.setup.user || "";
    store.loginRequired = !!store.setup.login_required;
    if (store.setup.needs_setup) {
      store.status = await get("/api/v1/status").catch(() => store.status);
      store.updatedAt = Date.now();
      return;
    }
    if (store.loginRequired && !store.signedIn) {
      Object.assign(store, { targets: [], agents: [], alerts: { active: [], history: [] }, status: null, error: "", updatedAt: Date.now() });
      return;
    }
    const [targets, agents, alerts, status] = await Promise.all([
      get("/api/v1/targets"),
      get("/api/v1/agents"),
      get("/api/v1/alerts").catch(() => ({ active: [], history: [] })),
      get("/api/v1/status").catch(() => null),
    ]);
    store.targets = targets;
    store.agents = agents;
    store.alerts = alerts;
    store.status = status;
    store.error = "";
    store.updatedAt = Date.now();
  } catch (err) {
    store.error = err.message;
  }
}
