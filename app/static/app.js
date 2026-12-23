'use strict';
const $ = id => document.getElementById(id);
let me, map, view = 'devices', devices = [], accounts = [], following = false;
const markers = new Map();
let styles, track = null, styleReady = false, flying = false, frame = null;

// Theme: follow the device unless the user picks one (remembered per browser)
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const THEMES = ['auto', 'light', 'dark'];
const theme = () => THEMES.includes(localStorage.theme) ? localStorage.theme : 'auto';
const isDark = () => theme() === 'dark' || (theme() === 'auto' && systemDark.matches);
const satellite = () => Boolean(styles.satellite.url) && localStorage.satellite === '1';
// Satellite view takes its roads and labels from the light style, whose outlined text reads over imagery
const mapStyle = () => !satellite() && isDark() ? styles.dark_style : styles.style;

// Imagery underneath, keeping only the roads, borders and names of the style
function hybrid(previous, next) {
  const { url, attribution, max_zoom: maxzoom } = styles.satellite;
  // Shop and bus stop icons are left out, as they bury the imagery
  const overlay = next.layers.filter(l => (l.type === 'symbol' && l['source-layer'] !== 'poi')
    || (l.type === 'line' && ['transportation', 'boundary'].includes(l['source-layer']) && !l.id.includes('casing')));
  return {
    ...next,
    sources: { ...next.sources, imagery: { type: 'raster', tiles: [url], tileSize: 256, maxzoom, attribution } },
    layers: [{ id: 'imagery', type: 'raster', source: 'imagery' },
      ...overlay.map(l => l.type === 'line' ? { ...l, paint: { ...l.paint, 'line-opacity': 0.55 } } : l)],
  };
}

function setBase() {
  const key = `${satellite()} ${mapStyle()}`;
  if (map.base === key) return;
  map.base = key;
  styleReady = false;
  map.setStyle(mapStyle(), { diff: false, transformStyle: satellite() ? hybrid : undefined });
}

function applyTheme() {
  document.documentElement.dataset.theme = isDark() ? 'dark' : 'light';
  if (map) setBase();
}
systemDark.addEventListener('change', applyTheme);

// OpenFreeMap's dark style has only flat buildings, so add the 3D ones it lacks
function addBuildings(target) {
  const layers = target.getStyle().layers;
  if (layers.some(l => l.type === 'fill-extrusion')) return;
  const flat = layers.find(l => l['source-layer'] === 'building');
  if (!flat) return;
  // Above the roads and railways, which would otherwise cross the buildings,
  // and below the labels that follow them
  const roads = layers.findLastIndex(l => l.type === 'line' && l['source-layer'] === 'transportation');
  target.addLayer({
    id: 'building-3d', type: 'fill-extrusion', source: flat.source, 'source-layer': 'building',
    minzoom: 14, filter: ['!', ['has', 'hide_3d']],
    paint: {
      'fill-extrusion-color': isDark() ? '#56617a' : '#dedbd5',
      'fill-extrusion-height': ['get', 'render_height'],
      'fill-extrusion-base': ['get', 'render_min_height'],
      'fill-extrusion-opacity': 0.85,
    },
  }, layers[roads + 1]?.id);
}

// Buildings coloured by use. The tiles give buildings no type and merge many into
// one shape, so they are split up here and matched to the land use they stand on,
// or without one, to the places (shops, schools) inside them.
const USES = {
  residential: { label: 'Residential', light: '#e6c35c', dark: '#b8963a', classes: ['residential'] },
  commercial: { label: 'Commercial', light: '#dd7257', dark: '#b9553d', classes: ['commercial', 'retail'],
    places: ['shop', 'grocery', 'clothing_store', 'alcohol_shop', 'bakery', 'butcher', 'music', 'restaurant', 'cafe', 'fast_food', 'ice_cream',
      'bar', 'beer', 'bank', 'office', 'lodging', 'fuel', 'car', 'bicycle', 'hairdresser', 'laundry', 'pharmacy', 'cinema', 'veterinary'] },
  industrial: { label: 'Industrial', light: '#a083c9', dark: '#8468b3', classes: ['industrial', 'quarry'] },
  education: { label: 'Education', light: '#5b9bd5', dark: '#4583bd', classes: ['school', 'university', 'college', 'kindergarten'],
    places: ['school', 'college'] },
  medical: { label: 'Medical', light: '#45b39d', dark: '#2f9480', classes: ['hospital'], places: ['hospital', 'doctors', 'dentist'] },
  other: { label: 'Other', light: '#dedbd5', dark: '#56617a', classes: ['library', 'stadium', 'bus_station', 'railway', 'military', 'cemetery', 'zoo', 'theme_park'],
    places: ['place_of_worship', 'town_hall', 'police', 'fire_station', 'museum', 'theatre'] },
};
const useOf = new Map(Object.entries(USES).flatMap(([use, { classes }]) => classes.map(c => [c, use])));
const useOfPlace = new Map(Object.entries(USES).flatMap(([use, { places = [] }]) => places.map(c => [c, use])));
const useColor = use => USES[use][isDark() ? 'dark' : 'light'];
const colorBuildings = () => localStorage.buildingUse !== '0';
let plain = null, usesShown = '', usesTimer = null;

const polygons = ({ type, coordinates }) => type === 'Polygon' ? [coordinates] : type === 'MultiPolygon' ? coordinates : [];

function inRing([x, y], ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function landUses(features) {
  const areas = features.filter(f => useOf.has(f.properties.class)).flatMap(f => polygons(f.geometry).map(rings => {
    const xs = rings[0].map(c => c[0]), ys = rings[0].map(c => c[1]);
    const size = Math.abs(rings[0].reduce((sum, [x, y], i, r) => {
      const [nx, ny] = r[(i + 1) % r.length];
      return sum + (x - xs[0]) * (ny - ys[0]) - (nx - xs[0]) * (y - ys[0]);
    }, 0));
    return { use: useOf.get(f.properties.class), rings, size,
      west: Math.min(...xs), east: Math.max(...xs), south: Math.min(...ys), north: Math.max(...ys) };
  }));
  // Smallest first, so a school inside a residential area counts as a school
  return areas.sort((a, b) => a.size - b.size);
}

function useAt(point, areas) {
  const [x, y] = point;
  return areas.find(a => x >= a.west && x <= a.east && y >= a.south && y <= a.north
    && inRing(point, a.rings[0]) && !a.rings.slice(1).some(hole => inRing(point, hole)))?.use;
}

// The most common use among the places inside a building
function useInside(ring, places) {
  let west = Infinity, east = -Infinity, south = Infinity, north = -Infinity;
  for (const [x, y] of ring) {
    west = Math.min(west, x); east = Math.max(east, x);
    south = Math.min(south, y); north = Math.max(north, y);
  }
  const votes = {};
  for (const { use, point } of places) {
    if (point[0] < west || point[0] > east || point[1] < south || point[1] > north || !inRing(point, ring)) continue;
    votes[use] = (votes[use] ?? 0) + 1;
  }
  return Object.entries(votes).sort((a, b) => b[1] - a[1])[0]?.[0];
}

// Runs on each style load, as a new style drops the added layer
function addBuildingUses() {
  usesShown = '';
  const layers = map.getStyle().layers;
  plain = layers.find(l => l.type === 'fill-extrusion' && l['source-layer'] === 'building') ?? null;
  if (plain) {
    const { 'source-layer': _, ...layer } = plain;
    map.addSource('building-uses', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({
      ...layer, id: 'building-uses', source: 'building-uses',
      paint: { ...plain.paint, 'fill-extrusion-color': ['match', ['get', 'use'],
        ...Object.keys(USES).filter(use => use !== 'other').flatMap(use => [use, useColor(use)]), useColor('other')] },
    }, plain.id);
  }
  showBuildingUses();
}

function showBuildingUses() {
  const on = Boolean(plain) && colorBuildings();
  if (plain) {
    map.setLayoutProperty('building-uses', 'visibility', on ? 'visible' : 'none');
    map.setLayoutProperty(plain.id, 'visibility', on ? 'none' : 'visible');
  }
  updateLegend();
  if (on) updateBuildingUses();
}

function updateBuildingUses() {
  if (!styleReady || !plain || !colorBuildings() || map.getZoom() < (plain.minzoom ?? 0)) return;
  const buildings = map.querySourceFeatures(plain.source, { sourceLayer: 'building' });
  const land = map.querySourceFeatures(plain.source, { sourceLayer: 'landuse' });
  const places = map.querySourceFeatures(plain.source, { sourceLayer: 'poi' }).flatMap(f =>
    useOfPlace.has(f.properties.class) ? [{ use: useOfPlace.get(f.properties.class), point: f.geometry.coordinates }] : []);
  // Most moves stay within the tiles already shown
  const key = `${land.length} ${places.length} ${buildings.map(f => f.id).join()}`;
  if (key === usesShown) return;
  usesShown = key;
  const areas = landUses(land);
  const features = buildings.flatMap(f => polygons(f.geometry).map(coordinates => {
    const ring = coordinates[0].slice(1);
    const center = [0, 1].map(i => ring.reduce((sum, c) => sum + c[i], 0) / ring.length);
    return { type: 'Feature', properties: { ...f.properties, use: useAt(center, areas) ?? useInside(coordinates[0], places) ?? 'other' }, geometry: { type: 'Polygon', coordinates } };
  }));
  map.getSource('building-uses').setData({ type: 'FeatureCollection', features });
}

// Tiles arrive in bursts, so handle them together
function queueBuildingUses() {
  usesTimer ??= setTimeout(() => { usesTimer = null; updateBuildingUses(); }, 200);
}

function updateLegend() {
  const legend = $('legend');
  if (!legend) return;
  legend.hidden = !plain || !colorBuildings() || map.getZoom() < (plain.minzoom ?? 0);
  legend.replaceChildren(...Object.entries(USES).map(([use, { label }]) =>
    h('div', {}, h('span', { className: 'dot', style: `background:${useColor(use)}` }), label)));
}

// Switch for the building colours, with their legend underneath
function buildingControl() {
  const button = h('button', { type: 'button', className: 'building-toggle' });
  const box = h('div', { className: 'maplibregl-ctrl building-control' },
    h('div', { className: 'maplibregl-ctrl-group' }, button), h('div', { id: 'legend', hidden: true }));
  const show = () => {
    button.title = colorBuildings() ? 'Show plain buildings' : 'Color buildings by land use';
    button.setAttribute('aria-label', 'Color buildings by land use');
    button.setAttribute('aria-pressed', String(colorBuildings()));
  };
  button.onclick = () => {
    localStorage.buildingUse = colorBuildings() ? '0' : '1';
    show();
    if (styleReady) showBuildingUses();
  };
  show();
  return { onAdd: () => box, onRemove: () => box.remove() };
}

const lineOf = coordinates => ({ type: 'Feature', geometry: { type: 'LineString', coordinates } });

function drawLine(id, coordinates) {
  if (map.getSource(id)) map.getSource(id).setData(lineOf(coordinates));
  else {
    map.addSource(id, { type: 'geojson', data: lineOf(coordinates) });
    map.addLayer({ id, type: 'line', source: id, paint: { 'line-width': 3 } });
  }
  map.setPaintProperty(id, 'line-color', track.color);
}

// The track without the points its marker has yet to reach
function passedTrack() {
  const { coordinates } = track;
  const path = markers.get(track.id)?.glide?.path;
  const ahead = path && coordinates.length >= path.length && samePlace(coordinates.at(-path.length), path[0]);
  return ahead ? coordinates.slice(0, -path.length) : coordinates;
}

// A new style drops added layers, so the track is drawn again after each load
function drawTrack() {
  if (!track || !styleReady) return;
  drawLine('track', passedTrack());
  drawTip();
}

// The end of the track is a short line of its own, cheap enough to redraw as the
// marker moves. It overlaps the track, so no gap shows while that is redrawn.
function drawTip() {
  if (!track || !styleReady) return;
  const passed = passedTrack();
  const tip = passed.slice(-3);
  if (passed !== track.coordinates) tip.push(markers.get(track.id).at);
  drawLine('track-tip', tip.length > 1 ? tip : []);
}

// Steps through automatic, light and dark
function themeControl() {
  const button = h('button', { type: 'button' });
  const box = h('div', { className: 'maplibregl-ctrl maplibregl-ctrl-group' }, button);
  const show = () => {
    button.className = `theme-toggle ${theme()}`;
    button.title = `Theme: ${theme() === 'auto' ? 'automatic' : theme()}`;
    button.setAttribute('aria-label', button.title);
  };
  button.onclick = () => {
    localStorage.theme = THEMES[(THEMES.indexOf(theme()) + 1) % THEMES.length];
    show();
    applyTheme();
  };
  show();
  return { onAdd: () => box, onRemove: () => box.remove() };
}

// Map/satellite switch, stacked with the zoom and globe buttons
function satelliteControl() {
  const button = h('button', { type: 'button', className: 'satellite-toggle' });
  const box = h('div', { className: 'maplibregl-ctrl maplibregl-ctrl-group' }, button);
  const show = () => {
    button.title = satellite() ? 'Show the map' : 'Show satellite imagery';
    button.setAttribute('aria-label', 'Satellite view');
    button.setAttribute('aria-pressed', String(satellite()));
  };
  button.onclick = () => {
    localStorage.satellite = satellite() ? '' : '1';
    show();
    setBase();
  };
  show();
  return { onAdd: () => box, onRemove: () => box.remove() };
}

// The panel can be folded away; the choice is remembered per browser
function showPanel(minimized) {
  $('panel').classList.toggle('min', minimized);
  const button = $('minimize');
  button.textContent = minimized ? '☰' : '–';
  button.title = minimized ? 'Show panel' : 'Minimize panel';
  button.setAttribute('aria-label', button.title);
  button.setAttribute('aria-expanded', String(!minimized));
}
$('minimize').onclick = () => {
  const minimized = !$('panel').classList.contains('min');
  localStorage.minimized = minimized ? '1' : '';
  showPanel(minimized);
};
showPanel(localStorage.minimized === '1');

// All text goes in as text nodes, so names can never be read as markup
function h(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children.flat().filter(c => c !== null && c !== undefined));
  return el;
}

async function api(path, method = 'GET', body) {
  const response = await fetch('/api/' + path, {
    method, headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && me) location.reload();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(Array.isArray(detail)
      ? detail.map(d => `${d.loc.at(-1)}: ${d.msg}`).join('; ')
      : detail || response.statusText);
  }
  return data;
}

function field(label, name, props = {}) {
  return h('label', {}, label, h('input', { name, required: true, ...props }));
}

function select(label, name, options, value) {
  const el = h('select', { name }, options.map(([v, text]) => h('option', { value: v }, text)));
  if (value !== undefined) el.value = value;
  return h('label', {}, label, el);
}

function form(title, fields, button, submit) {
  const error = h('div', { className: 'error' });
  return h('form', {
    onsubmit: async event => {
      event.preventDefault();
      error.textContent = '';
      try { await submit(Object.fromEntries(new FormData(event.target))); }
      catch (e) { error.textContent = e.message; }
    },
  }, h('h3', {}, title), fields, h('button', { className: 'primary' }, button), error);
}

const action = (label, run, className = '') => h('button', {
  type: 'button', className,
  onclick: async () => { try { await run(); } catch (e) { alert(e.message); } },
}, label);

// Sign in and first-run setup ----------------------------------------------

async function start() {
  const state = await api('state');
  me = state.user;
  styles = state;
  applyTheme();
  if (me) return showMap(state);
  const setup = state.setup;
  const fields = [
    field('Username', 'username', { autocomplete: 'username', pattern: '[A-Za-z0-9_\\-]{1,32}' }),
    field('Password', 'password', { type: 'password', minLength: setup ? 10 : 1, autocomplete: setup ? 'new-password' : 'current-password' }),
    setup ? field('Account name (e.g. your household)', 'account') : null,
    setup && state.setup_token_required ? field('Setup token', 'token', { type: 'password' }) : null,
  ];
  $('gate').replaceChildren(form(setup ? 'Create the global admin' : 'Sign in', fields,
    setup ? 'Create' : 'Sign in', async values => {
      await api(setup ? 'setup' : 'login', 'POST', values);
      location.reload();
    }));
  $('gate').hidden = false;
}

// Map ------------------------------------------------------------------------

async function showMap(state) {
  $('panel').hidden = false;
  $('who').textContent = `${me.username} · ${me.account}`;
  document.querySelector('[data-view=admin]').hidden = me.role === 'member';
  document.querySelectorAll('[data-view]').forEach(b => { b.onclick = () => { view = b.dataset.view; render(); }; });

  map = new maplibregl.Map({ container: 'map', center: [-40, 30], zoom: 1.5 });
  // Globe when zoomed out; MapLibre blends to a flat map as you zoom in
  map.on('style.load', () => { styleReady = true; map.setProjection({ type: 'globe' }); addBuildings(map); addBuildingUses(); drawTrack(); });
  map.on('sourcedata', e => { if (e.tile && e.sourceId === plain?.source) queueBuildingUses(); });
  map.on('moveend', queueBuildingUses);
  map.on('zoomend', updateLegend);
  setBase();
  map.addControl(new maplibregl.NavigationControl(), 'top-right');
  map.addControl(new maplibregl.GlobeControl(), 'top-right');
  if (styles.satellite.url) map.addControl(satelliteControl(), 'top-right');
  map.addControl(themeControl(), 'top-right');
  map.addControl(buildingControl(), 'top-right');

  // Fitting before the map has fully loaded zooms to the wrong level
  const loaded = new Promise(resolve => map.once('load', resolve));
  await refresh();
  render();
  loaded.then(fit);
  const events = new EventSource('/api/events');
  events.onmessage = event => {
    const { device_id, ...point } = JSON.parse(event.data);
    const device = devices.find(d => d.id === device_id);
    if (!device) return refresh().then(render);
    device.last = point;
    const duration = place(device, true);
    extendTrack(device_id, point);
    // Move with the marker, but let the flight to a newly picked device finish
    if (following === device_id && !flying) {
      map.easeTo({ center: [point.lon, point.lat], ...(duration && { duration, easing: t => t }) });
    }
    if (view === 'devices') render();
  };
  // Catch up on anything missed while the connection was down
  let dropped = false;
  events.onerror = () => { dropped = true; };
  events.onopen = () => {
    if (!dropped) return;
    dropped = false;
    refresh().then(render);
    if (track) loadTrack(track.id);
  };
}

async function refresh() {
  [devices, accounts] = await Promise.all([api('devices'), api('accounts')]);
  for (const [id, marker] of markers) {
    if (!devices.some(d => d.id === id)) { marker.remove(); markers.delete(id); }
  }
  devices.forEach(place);
}

// Markers glide between live updates that come close together, taking as long as
// the last two were apart. After a longer silence or a big jump they go straight there.
const GLIDE_MS = 6000, GLIDE_METERS = 2000;
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const samePlace = (a, b) => a[0] === b[0] && a[1] === b[1];
const meters = (a, b) => 111320 * Math.hypot((b[0] - a[0]) * Math.cos(a[1] * Math.PI / 180), b[1] - a[1]);

// Move a gliding marker to where it should be by now
function advance(marker) {
  const { glide } = marker;
  if (!glide) return;
  const now = performance.now();
  let distance = glide.speed * (now - glide.time);
  glide.time = now;
  while (glide.path.length) {
    const next = glide.path[0], leg = meters(marker.at, next);
    if (leg > distance) {
      const part = distance / leg;
      marker.at = marker.at.map((v, i) => v + (next[i] - v) * part);
      return;
    }
    distance -= leg;
    marker.at = glide.path.shift();
  }
  marker.glide = null;
}

function animate() {
  frame = null;
  for (const [id, marker] of markers) {
    if (!marker.glide) continue;
    const ahead = marker.glide.path.length;
    advance(marker);
    marker.setLngLat(marker.at);
    if (track?.id === id) (marker.glide?.path.length === ahead ? drawTip : drawTrack)();
    if (marker.glide) frame ??= requestAnimationFrame(animate);
  }
}

// Send a marker to a position; returns how long it will take, 0 if it is there at once
function moveMarker(marker, target, duration) {
  advance(marker);
  // Points not reached yet stay on the way, so the marker keeps to its track
  const path = marker.glide?.path ?? [];
  const lengthOf = route => route.reduce((sum, p, i) => sum + meters(i ? route[i - 1] : marker.at, p), 0);
  if (marker.at && samePlace(path.at(-1) ?? marker.at, target)) return path.length ? lengthOf(path) / marker.glide.speed : 0;
  const route = [...path, target];
  const length = marker.at ? lengthOf(route) : 0;
  if (duration > 0 && length > 0 && length <= GLIDE_METERS) {
    marker.glide = { path: route, speed: length / duration, time: performance.now() };
    frame ??= requestAnimationFrame(animate);
    return duration;
  }
  marker.glide = null;
  marker.at = target;
  return 0;
}

function place(device, live = false) {
  if (!device.last) return 0;
  let marker = markers.get(device.id);
  if (!marker) {
    const el = h('div', { className: 'marker', onclick: () => focus(device.id) });
    marker = new maplibregl.Marker({ element: el, opacityWhenCovered: '0', subpixelPositioning: true });
    markers.set(device.id, marker);
  }
  const el = marker.getElement();
  el.textContent = device.tid;
  el.title = device.label;
  el.style.background = device.color;
  let duration = 0;
  if (live) {
    const now = performance.now(), gap = now - marker.heard;
    marker.heard = now;
    if (gap <= GLIDE_MS && !reducedMotion.matches) duration = gap;
  }
  duration = moveMarker(marker, [device.last.lon, device.last.lat], duration);
  marker.setLngLat(marker.at).addTo(map);
  return duration;
}

function fit() {
  const seen = devices.filter(d => d.last);
  if (!seen.length) return;
  const bounds = new maplibregl.LngLatBounds();
  seen.forEach(d => bounds.extend([d.last.lon, d.last.lat]));
  // fitBounds can overshoot on a single point in globe view, so go there directly
  const sw = bounds.getSouthWest(), ne = bounds.getNorthEast();
  if (sw.lng === ne.lng && sw.lat === ne.lat) map.jumpTo({ center: sw, zoom: 14 });
  else map.fitBounds(bounds, { padding: 80, maxZoom: 14, duration: 0 });
}

async function focus(id) {
  const device = devices.find(d => d.id === id);
  if (!device.last) return;
  following = id;
  map.stop();
  flying = true;
  map.once('moveend', () => { flying = false; });
  map.flyTo({ center: [device.last.lon, device.last.lat], zoom: Math.max(map.getZoom(), 14) });
  await loadTrack(id);
}

async function loadTrack(id) {
  const device = devices.find(d => d.id === id);
  if (!device) return;
  const coordinates = await api(`devices/${id}/track`);
  track = { id, color: device.color, coordinates };
  drawTrack();
}

// Add each new position to the line that is showing
function extendTrack(id, point) {
  if (track?.id !== id) return;
  const { coordinates } = track;
  const last = coordinates.at(-1);
  if (last && last[0] === point.lon && last[1] === point.lat) return;
  coordinates.push([point.lon, point.lat]);
  drawTrack();
}

// Panels -----------------------------------------------------------------

function ago(time) {
  const s = Math.max(0, Date.now() / 1000 - time);
  if (s < 90) return 'just now';
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

const accountName = id => accounts.find(a => a.id === id)?.name ?? '';
const accountOptions = () => accounts.map(a => [a.id, a.name]);
const reload = async () => { await refresh(); await render(); };

async function render() {
  const content = $('content');
  if (view === 'devices') content.replaceChildren(...deviceList());
  else if (view === 'me') content.replaceChildren(...mine());
  else content.replaceChildren(...await manage());
}

function deviceList() {
  const rows = devices.map(d => h('div', { className: 'row' },
    h('div', {}, h('span', { className: 'dot', style: `background:${d.color}` }), h('strong', {}, d.label)),
    h('div', { className: 'muted' }, [
      me.role === 'global' ? accountName(d.account_id) : null,
      `${d.ot_user}/${d.device}`,
      d.last ? ago(d.last.time) : 'no location yet',
      d.last?.batt != null ? `${d.last.batt}%` : null,
    ].filter(Boolean).join(' · ')),
    d.last ? action('Show', () => focus(d.id)) : null,
    action('Locate now', () => api(`devices/${d.id}/locate`, 'POST', {})),
    me.role === 'member' ? null : [
      action('Set up phone', () => setUp(d)),
      action('Edit', () => edit(d)),
      action('Delete', async () => {
        if (!confirm(`Delete ${d.label}, its login and its location history?`)) return;
        await api(`devices/${d.id}`, 'DELETE');
        await reload();
      }, 'danger'),
    ]));
  return [
    h('h2', {}, 'Devices'),
    rows.length ? h('div', {}, rows) : h('p', { className: 'muted' }, me.role === 'member' ? 'No devices yet.' : 'No devices yet. Add one under Manage.'),
    action('Show everyone', () => { following = false; fit(); }),
  ];
}

function mine() {
  return [
    form('Change password', [
      field('Current password', 'current', { type: 'password', autocomplete: 'current-password' }),
      field('New password', 'password', { type: 'password', minLength: 10, autocomplete: 'new-password' }),
    ], 'Change', async values => { await api('password', 'POST', values); alert('Password changed.'); await render(); }),
    action('Sign out', async () => { await api('logout', 'POST', {}); location.reload(); }),
  ];
}

async function manage() {
  const users = await api('users');
  const global = me.role === 'global';
  const roles = [['member', 'Member (view)'], ['admin', 'Account admin'], ...(global ? [['global', 'Global admin']] : [])];
  return [
    form('Add device', [
      select('Account', 'account_id', accountOptions(), me.account_id),
      field('Person (topic name, e.g. alex)', 'ot_user', { pattern: '[A-Za-z0-9_\\-]{1,32}' }),
      field('Device (e.g. phone)', 'device', { pattern: '[A-Za-z0-9_\\-]{1,32}' }),
      field('Label on the map', 'label'),
      field('Tracker ID (1-2 characters)', 'tid', { maxLength: 2, pattern: '[A-Za-z0-9]{1,2}' }),
      field('Color', 'color', { type: 'color', value: '#2b6cb0' }),
    ], 'Add', async values => {
      await api('devices', 'POST', { ...values, account_id: Number(values.account_id) });
      view = 'devices';
      await reload();
    }),
    h('h3', {}, 'Users'),
    h('div', {}, users.map(u => h('div', { className: 'row' },
      h('strong', {}, u.username), h('div', { className: 'muted' }, `${accountName(u.account_id)} · ${u.role}`),
      u.id === me.id ? null : [
        action('Reset password', async () => {
          const password = prompt(`New password for ${u.username} (10+ characters)`);
          if (password) await api(`users/${u.id}`, 'PATCH', { password });
        }),
        action('Delete', async () => {
          if (confirm(`Delete user ${u.username}?`)) { await api(`users/${u.id}`, 'DELETE'); await render(); }
        }, 'danger'),
      ]))),
    form('Add user', [
      select('Account', 'account_id', accountOptions(), me.account_id),
      field('Username', 'username', { autocomplete: 'off', pattern: '[A-Za-z0-9_\\-]{1,32}' }),
      field('Password', 'password', { type: 'password', minLength: 10, autocomplete: 'new-password' }),
      select('Role', 'role', roles),
    ], 'Add', async values => {
      await api('users', 'POST', { ...values, account_id: Number(values.account_id) });
      await render();
    }),
    h('h3', {}, 'Accounts'),
    h('div', {}, accounts.map(a => h('div', { className: 'row' }, h('strong', {}, a.name), ' ',
      action('Rename', async () => {
        const name = prompt('Account name', a.name);
        if (name) { await api(`accounts/${a.id}`, 'PATCH', { name }); await reload(); }
      }),
      global && a.id !== me.account_id ? action('Delete', async () => {
        if (!confirm(`Delete ${a.name} with all its users, devices and history?`)) return;
        await api(`accounts/${a.id}`, 'DELETE');
        await reload();
      }, 'danger') : null))),
    global ? form('Add account', [field('Name', 'name')], 'Add', async values => {
      await api('accounts', 'POST', values);
      await reload();
    }) : null,
  ].filter(Boolean);
}

function open(...children) {
  const dialog = $('dialog');
  dialog.replaceChildren(...children, action('Close', () => dialog.close()));
  dialog.showModal();
}

function edit(d) {
  open(form(`Edit ${d.label}`, [
    field('Label', 'label', { value: d.label }),
    field('Tracker ID', 'tid', { value: d.tid, maxLength: 2 }),
    field('Color', 'color', { type: 'color', value: d.color }),
  ], 'Save', async values => {
    await api(`devices/${d.id}`, 'PATCH', values);
    $('dialog').close();
    await reload();
  }));
}

async function setUp(d) {
  const once = await api(`devices/${d.id}/provision`, 'POST', {});
  const qr = h('div');
  qr.innerHTML = once.qr;  // SVG drawn by our own server
  open(
    h('h2', {}, `Set up ${d.label}`),
    h('p', {}, `Install OwnTracks on the phone, then scan this with its camera. The code works once and expires in ${once.minutes} minutes.`),
    qr,
    h('p', {}, h('a', { href: once.link }, 'Open in OwnTracks (if you are on that phone)')),
    h('p', { className: 'muted' }, 'Setting up again gives the device a new password and disconnects the old one.'),
    action('Download config file instead', async () => {
      const { configuration } = await api(`devices/${d.id}/otrc`, 'POST', {});
      const url = URL.createObjectURL(new Blob([JSON.stringify(configuration, null, 2)], { type: 'application/json' }));
      h('a', { href: url, download: `${d.ot_user}-${d.device}.otrc` }).click();
      URL.revokeObjectURL(url);
    }),
  );
}

start().catch(e => { document.body.append(h('p', { className: 'error' }, e.message)); });
