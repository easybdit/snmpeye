<script setup>
// Network map from LLDP neighbours and hand-made links. Plain SVG, refreshed every 60 seconds.
// Devices sit on a circle until an admin drags them to a place of their own (`editable`).
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api, get } from "../lib/api.js";
import { store } from "../lib/store.js";
import { t } from "../lib/i18n.js";

const props = defineProps({ editable: { type: Boolean, default: false } });

const REFRESH_MS = 60000;
const CX = 300;
const CY = 300;
const R = 200;   // radius of the known devices
const UR = 265;  // radius of unknown neighbours, outside the circle
const VIEW = "-40 -40 680 680";
const PORT_LABEL_LIMIT = 40;
const COLOR = { up: "#22c55e", down: "#ef4444", unknown: "#94a3b8" };

const data = ref({ nodes: [], edges: [] });
const error = ref("");
const saved = ref({ positions: {}, links: [] });
const canEdit = computed(() => props.editable && store.signedIn && store.role === "admin");
let timer = null;

async function load() {
  try {
    const [d, custom] = await Promise.all([get("/api/v1/topology"), get("/api/v1/map-layout")]);
    if (!drag) saved.value = custom;
    data.value = { nodes: d?.nodes ?? [], edges: d?.edges ?? [] };
    error.value = "";
  } catch (err) {
    error.value = err.message;
  }
}

async function save(next) {
  try {
    saved.value = await api("PUT", "/api/v1/map-layout", next);
    await load();
  } catch (err) { error.value = err.message; }
}

// ---- drag a device to its place
const svg = ref(null);
let drag = null; // { name, moved }
function point(ev) {
  const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(svg.value.getScreenCTM().inverse());
  return [Math.min(600, Math.max(0, p.x)), Math.min(600, Math.max(0, p.y))];
}
function startDrag(ev, name) {
  if (!canEdit.value) return;
  drag = { name, moved: false };
  ev.currentTarget.setPointerCapture(ev.pointerId);
}
function moveDrag(ev) {
  if (!drag) return;
  drag.moved = true;
  saved.value = { ...saved.value, positions: { ...saved.value.positions, [drag.name]: point(ev) } };
}
async function endDrag() {
  const moved = drag?.moved;
  drag = null;
  if (moved) await save(saved.value);
}
function open(p) { if (!canEdit.value && p.known && p.up !== null) location.hash = "#/device/" + encodeURIComponent(p.name); }

// ---- links that LLDP cannot see
const link = ref({ from: "", to: "", label: "" });
async function addLink() {
  await save({ ...saved.value, links: [...saved.value.links, { ...link.value }] });
  if (!error.value) link.value = { from: "", to: "", label: "" };
}
const removeLink = (i) => save({ ...saved.value, links: saved.value.links.filter((_, k) => k !== i) });

function colourFor(p) {
  if (!p.known) return COLOR.unknown;
  if (p.up === true) return COLOR.up;
  if (p.up === false) return COLOR.down;
  return COLOR.unknown;
}

const layout = computed(() => {
  const nodes = data.value.nodes;
  const edges = data.value.edges;
  const pos = new Map();
  const angleOf = new Map();
  const n = Math.max(nodes.length, 1);

  // Known devices sit evenly on the circle.
  nodes.forEach((node, i) => {
    const a = (2 * Math.PI * i) / n - Math.PI / 2;
    angleOf.set(node.name, a);
    pos.set(node.name, { name: node.name, x: CX + R * Math.cos(a), y: CY + R * Math.sin(a), a, up: node.up, known: true });
  });

  // Unknown neighbours go outside the circle, next to the device that reports them.
  const anchorFor = new Map();
  for (const e of edges) {
    for (const [near, far] of [[e.from, e.to], [e.to, e.from]]) {
      if (angleOf.has(far) || anchorFor.has(far)) continue;
      anchorFor.set(far, angleOf.has(near) ? angleOf.get(near) : null);
    }
  }
  const groups = new Map();
  for (const [name, anchor] of anchorFor) {
    const key = anchor === null ? "none" : anchor;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(name);
  }
  for (const [key, names] of groups) {
    const base = key === "none" ? -Math.PI / 2 : key;
    names.forEach((name, k) => {
      const a = base + (k - (names.length - 1) / 2) * 0.14;
      pos.set(name, { name, x: CX + UR * Math.cos(a), y: CY + UR * Math.sin(a), a, up: null, known: false });
    });
  }

  for (const [name, xy] of Object.entries(saved.value.positions)) {
    const p = pos.get(name);
    if (p) Object.assign(p, { x: xy[0], y: xy[1], placed: true });
  }

  const at = (name) => pos.get(name) ?? { x: CX, y: CY };
  const lines = edges.map((e, i) => {
    const A = at(e.from);
    const B = at(e.to);
    return {
      key: i,
      x1: A.x, y1: A.y, x2: B.x, y2: B.y,
      fromPort: e.from_port,
      toPort: e.to_port,
      manual: !!e.manual,
      label: e.label,
      middle: { x: (A.x + B.x) / 2, y: (A.y + B.y) / 2 - 5 },
      // Port labels sit 20% and 80% along the line, so each end has its own text.
      fromAt: { x: A.x + (B.x - A.x) * 0.2, y: A.y + (B.y - A.y) * 0.2 },
      toAt: { x: A.x + (B.x - A.x) * 0.8, y: A.y + (B.y - A.y) * 0.8 },
    };
  });

  const nodeList = [...pos.values()].map((p) => {
    const cos = Math.cos(p.a);
    const dist = p.known ? R + 30 : UR + 22;
    if (p.placed) return { ...p, fill: colourFor(p), labelX: p.x, labelY: p.y + 26, anchor: "middle" };
    return {
      ...p,
      fill: colourFor(p),
      labelX: CX + dist * cos,
      labelY: CY + dist * Math.sin(p.a),
      anchor: cos > 0.2 ? "start" : cos < -0.2 ? "end" : "middle",
    };
  });

  const showPorts = edges.length <= PORT_LABEL_LIMIT;
  return { nodes: nodeList, lines, showPorts };
});

onMounted(() => {
  load();
  timer = setInterval(load, REFRESH_MS);
});

onUnmounted(() => {
  clearInterval(timer);
  timer = null;
});
</script>

<template>
  <section class="card space-y-4">
    <div>
      <h2 class="text-base font-semibold">{{ t("topology.title") }}</h2>
      <p class="text-sm text-slate-500">{{ t("topology.intro") }}</p>
    </div>
    <p v-if="error" class="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ error }}</p>

    <div v-if="data.nodes.length" class="overflow-x-auto">
      <svg ref="svg" :viewBox="VIEW" role="img" :aria-label="t('topology.title')" class="mx-auto block h-auto w-full max-w-3xl">
        <line
          v-for="l in layout.lines"
          :key="'e' + l.key"
          :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2"
          stroke="currentColor"
          class="text-slate-400 dark:text-slate-500"
          stroke-width="1.5"
          :stroke-dasharray="l.manual ? '6 4' : null"
        />
        <text v-for="l in layout.lines.filter((x) => x.label)" :key="'ml' + l.key" :x="l.middle.x" :y="l.middle.y" font-size="10" text-anchor="middle" class="fill-current text-slate-500">{{ l.label }}</text>
        <template v-if="layout.showPorts">
          <text
            v-for="l in layout.lines.filter((x) => x.fromPort)"
            :key="'fp' + l.key"
            :x="l.fromAt.x" :y="l.fromAt.y"
            font-size="9"
            text-anchor="middle"
            class="fill-current text-slate-500"
          >{{ l.fromPort }}</text>
          <text
            v-for="l in layout.lines.filter((x) => x.toPort)"
            :key="'tp' + l.key"
            :x="l.toAt.x" :y="l.toAt.y"
            font-size="9"
            text-anchor="middle"
            class="fill-current text-slate-500"
          >{{ l.toPort }}</text>
        </template>
        <g v-for="p in layout.nodes" :key="'n' + p.name" :data-node="p.name" :class="canEdit ? 'cursor-move' : p.up !== null ? 'cursor-pointer' : ''" :style="canEdit ? 'touch-action: none' : ''"
          @pointerdown="startDrag($event, p.name)" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="endDrag" @click="open(p)">
          <circle :cx="p.x" :cy="p.y" r="14" :fill="p.fill" stroke="#ffffff" stroke-width="2">
            <title>{{ p.known ? p.name : p.name + ' (' + t('topology.unknown') + ')' }}</title>
          </circle>
          <text
            :x="p.labelX" :y="p.labelY"
            font-size="12"
            dy="0.35em"
            :text-anchor="p.anchor"
            class="fill-current text-slate-700 dark:text-slate-200"
          >{{ p.name }}</text>
        </g>
      </svg>
    </div>

    <p v-if="data.nodes.length && !data.edges.length" class="py-2 text-center text-sm text-slate-500">{{ t("topology.noLinks") }}</p>
    <p v-else-if="!data.nodes.length && !error" class="py-6 text-center text-sm text-slate-500">{{ t("topology.none") }}</p>

    <template v-if="canEdit">
      <p class="text-sm text-slate-500">{{ t("map.dragHint") }}</p>
      <form class="grid gap-4 sm:grid-cols-4" @submit.prevent="addLink">
        <label><span class="label">{{ t("map.from") }}</span><input v-model.trim="link.from" required maxlength="128" list="map-names" class="input" /></label>
        <label><span class="label">{{ t("map.to") }}</span><input v-model.trim="link.to" required maxlength="128" list="map-names" class="input" /></label>
        <label><span class="label">{{ t("map.label") }}</span><input v-model="link.label" maxlength="40" class="input" /></label>
        <div class="flex items-end gap-2">
          <button type="submit" class="btn btn-primary">{{ t("map.addLink") }}</button>
          <button v-if="Object.keys(saved.positions).length" type="button" class="btn" @click="save({ ...saved, positions: {} })">{{ t("map.reset") }}</button>
        </div>
        <datalist id="map-names"><option v-for="n in data.nodes" :key="n.name" :value="n.name" /></datalist>
      </form>
      <ul v-if="saved.links.length" class="space-y-2 text-sm">
        <li v-for="(l, i) in saved.links" :key="i" class="flex flex-wrap items-center gap-3">
          <span>{{ l.from }} – {{ l.to }}<span v-if="l.label" class="text-slate-500"> ({{ l.label }})</span></span>
          <button type="button" class="btn btn-danger" @click="removeLink(i)">{{ t("form.delete") }}</button>
        </li>
      </ul>
    </template>
  </section>
</template>
