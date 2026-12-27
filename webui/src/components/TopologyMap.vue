<script setup>
// Network map from LLDP neighbours. Plain SVG, nodes on a circle, refreshed every 60 seconds.
import { computed, onMounted, onUnmounted, ref } from "vue";
import { get } from "../lib/api.js";
import { t } from "../lib/i18n.js";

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
let timer = null;

async function load() {
  try {
    const d = await get("/api/v1/topology");
    data.value = { nodes: d?.nodes ?? [], edges: d?.edges ?? [] };
    error.value = "";
  } catch (err) {
    error.value = err.message;
  }
}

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

  const at = (name) => pos.get(name) ?? { x: CX, y: CY };
  const lines = edges.map((e, i) => {
    const A = at(e.from);
    const B = at(e.to);
    return {
      key: i,
      x1: A.x, y1: A.y, x2: B.x, y2: B.y,
      fromPort: e.from_port,
      toPort: e.to_port,
      // Port labels sit 20% and 80% along the line, so each end has its own text.
      fromAt: { x: A.x + (B.x - A.x) * 0.2, y: A.y + (B.y - A.y) * 0.2 },
      toAt: { x: A.x + (B.x - A.x) * 0.8, y: A.y + (B.y - A.y) * 0.8 },
    };
  });

  const nodeList = [...pos.values()].map((p) => {
    const cos = Math.cos(p.a);
    const dist = p.known ? R + 30 : UR + 22;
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
      <svg :viewBox="VIEW" role="img" :aria-label="t('topology.title')" class="mx-auto block h-auto w-full max-w-3xl">
        <line
          v-for="l in layout.lines"
          :key="'e' + l.key"
          :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2"
          stroke="currentColor"
          class="text-slate-400 dark:text-slate-500"
          stroke-width="1.5"
        />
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
        <g v-for="p in layout.nodes" :key="'n' + p.name">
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
  </section>
</template>
