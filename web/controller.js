const serial = navigator.serial;
const form = document.querySelector('#settings');
const fields = form.elements;
const get = (id) => document.getElementById(id);
const canvas = get('wave');
const ctx = canvas.getContext('2d');
const keys = ['amplitude', 'frequency', 'phase', 'delay', 'width'];
const sweepKeys = ['sweepEnd', 'sweepDuration'];
const wheelSteps = { amplitude: 0.1125, frequency: 1, phase: 1, delay: 0.1,
  width: 0.1, sweepEnd: 1, sweepDuration: 0.1, jogSpeed: 1 };
let link, state, connecting = false, busy = false;
let jogDirection = 0, jogDirty = false;
let jogTimer;
let pendingLight = null;
const lightChannel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('vibration-light') : null;

function reportLight() {
  const connected = Boolean(link && state && !link.closing);
  const on = connected && state.light;
  const button = get('light-toggle');
  button.disabled = !connected || busy;
  button.textContent = on ? 'Light off' : 'Light on';
  button.setAttribute('aria-pressed', String(Boolean(on)));
  if (connected) lightChannel?.postMessage({ type: 'status', connected, on });
}

function requestLight(on) {
  if (!link || !state || link.closing) return;
  if (busy) pendingLight = on;
  else void runAction(on ? 'LIGHT 1' : 'LIGHT 0');
}

get('light-toggle').addEventListener('click', () => requestLight(!state?.light));
lightChannel?.addEventListener('message', ({ data }) => {
  if (data?.type === 'status-request') reportLight();
  if (data?.type === 'set' && typeof data.on === 'boolean') requestLight(data.on);
});

function message(text, error = false) {
  get('message').textContent = text;
  get('message').dataset.error = error;
}

function refresh() {
  const connected = Boolean(link && state);
  const running = connected && state.running;
  get('connection').textContent = connected ? 'USB connected' : connecting ? 'Connecting' : 'Disconnected';
  get('connect').textContent = connected ? 'Disconnect' : 'Connect USB';
  get('connect').disabled = !serial || connecting || busy;
  const jogging = connected && state.jogRate !== 0;
  const motion = running
    ? state.sweep ? `Running · ${state.liveFrequency.toFixed(2)} Hz` : 'Running'
    : 'Stopped';
  get('motion').textContent = jogging ? (running ? motion + ' · Jogging' : 'Jogging') : motion;
  for (const [id, direction] of [['jog-negative', -1], ['jog-positive', 1]]) {
    const button = get(id);
    button.disabled = !connected;
    button.dataset.held = jogDirection === direction;
  }
  reportLight();
  get('apply').disabled = !connected || busy;
  get('start').disabled = !connected || running || busy;
  get('stop').disabled = !connected;
  const sweeping = fields.sweep.checked;
  get('sweep-fields').hidden = !sweeping;
  get('frequency-label').textContent = sweeping ? 'Start frequency' : 'Frequency';
  for (const key of sweepKeys) fields[key].disabled = !sweeping;
}

function plot() {
  const values = Object.fromEntries(keys.map((key) => [key, fields[key].valueAsNumber]));
  const { amplitude, phase, delay, width } = values;
  const sweeping = fields.sweep.checked;
  const frequency = sweeping && state?.running ? state.liveFrequency : values.frequency;
  for (const button of get('presets').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', Number(button.dataset.phase) === phase % 360);
  }
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const scale = window.devicePixelRatio || 1;
  canvas.width = w * scale;
  canvas.height = h * scale;
  ctx.scale(scale, scale);
  if (!Object.values(values).every(Number.isFinite) || amplitude <= 0 || frequency <= 0) {
    get('timing').textContent = 'Enter valid settings to preview the timing.';
    return;
  }

  const left = 12, span = w - 24, middle = 78, height = 53;
  const period = 1000 / frequency;
  const flashTime = phase % 360 / 360 * period + delay;
  const flash = (flashTime / period) % 1;
  const pulse = Math.min(width / period, 1);
  if (fields.strobe.checked && flash >= 0 && pulse > 0) {
    ctx.fillStyle = '#ffca7550';
    const visible = Math.min(pulse, 1 - flash);
    ctx.fillRect(left + flash * span, 12, visible * span, 132);
    if (pulse > visible) ctx.fillRect(left, 12, (pulse - visible) * span, 132);
    ctx.fillStyle = '#ffca75';
    ctx.fillRect(left + flash * span, 12, 2, 132);
  }
  ctx.font = '12px system-ui';
  for (let i = 0; i <= 4; i++) {
    const x = left + span * i / 4;
    ctx.fillStyle = '#324256';
    ctx.fillRect(x, 12, 1, 132);
    ctx.fillStyle = '#abbcd2';
    ctx.textAlign = i === 0 ? 'left' : i === 4 ? 'right' : 'center';
    ctx.fillText(`${i * 90}°`, x, 163);
  }
  ctx.fillStyle = '#324256';
  ctx.fillRect(left, middle, span, 1);
  ctx.strokeStyle = '#61e4d3';
  ctx.lineWidth = 2;
  ctx.beginPath();
  for (let i = 0; i <= 256; i++) {
    const x = left + span * i / 256;
    const y = middle - height * Math.sin(2 * Math.PI * i / 256);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
  if (sweeping) {
    const timing = fields.strobe.checked ? `Selected flash phase ${phase % 360}° · Delay ${delay} ms` : 'Strobe disabled';
    get('timing').textContent = `±${amplitude}° amplitude · Preview at ${frequency.toFixed(2)} Hz · ${timing}`;
    return;
  }
  get('timing').textContent = fields.strobe.checked
    ? `±${amplitude}° amplitude · ${period.toFixed(2)} ms per cycle · Flash at ${(flash * 360).toFixed(2)}° after delay`
    : `±${amplitude}° amplitude · ${period.toFixed(2)} ms per cycle · Strobe disabled`;
}

function fill(snapshot) {
  for (const key of keys) fields[key].value = snapshot[key];
  fields.strobe.checked = snapshot.strobe;
  fields.sweep.checked = snapshot.sweep;
  if (snapshot.sweep) {
    for (const key of sweepKeys) fields[key].value = snapshot[key];
  }
  refresh();
  plot();
}

function receive(session, line) {
  if (line.startsWith('STATE ')) {
    const next = JSON.parse(line.slice(6));
    if (next.amplitudeUnit !== 'deg') throw new Error('Update the Pico firmware to use amplitude in degrees.');
    if (typeof next.light !== 'boolean') throw new Error('Update the Pico firmware to use light mode.');
    if (!Number.isFinite(next.jogRate)) throw new Error('Update the Pico firmware to use the jog controls.');
    if (typeof next.sweep !== 'boolean') throw new Error('Update the Pico firmware to use frequency sweep.');
    if (typeof next.running !== 'boolean' || typeof next.strobe !== 'boolean' ||
        ![...keys, ...sweepKeys, 'liveFrequency'].every((key) => Number.isFinite(next[key]))) throw new Error('Invalid controller status.');
    state = next;
    session.pending?.resolve(next);
    refresh();
    if (next.sweep) plot();
  } else if (line.startsWith('ERR ')) {
    const error = new Error(line.slice(4));
    if (session.pending) session.pending.reject(error);
    else message(error.message, true);
  }
}

async function read(session) {
  const decoder = new TextDecoder();
  let lines = '';
  try {
    while (!session.closing) {
      const { value, done } = await session.reader.read();
      if (done) break;
      lines += decoder.decode(value, { stream: true });
      let newline;
      while ((newline = lines.indexOf('\n')) >= 0) {
        receive(session, lines.slice(0, newline).trim());
        lines = lines.slice(newline + 1);
      }
      if (lines.length > 4096) throw new Error('Unexpected serial data.');
    }
  } catch (error) {
    session.pending?.reject(error);
    if (!session.closing) message(error.message, true);
  } finally {
    session.reader.releaseLock();
    session.pending?.reject(new Error('USB connection closed.'));
    if (!session.closing) void close(session, false, 'USB connection closed.');
  }
}

async function command(session, text) {
  if (session.pending || session.closing) throw new Error('Serial connection is busy.');
  let timer;
  try {
    const response = new Promise((resolve, reject) => {
      session.pending = { resolve, reject };
      timer = setTimeout(() => reject(new Error('No controller response.')), 850);
    });
    const write = session.writer.write(new TextEncoder().encode(text + '\n'));
    const [, snapshot] = await Promise.all([write, response]);
    return snapshot;
  } finally {
    clearTimeout(timer);
    session.pending = null;
  }
}

async function close(session, sendStop, text = 'Disconnected.') {
  if (session.closing) return;
  clearInterval(session.heartbeat);
  jogDirection = 0;
  jogDirty = false;
  clearInterval(jogTimer);
  jogTimer = undefined;
  if (sendStop && !session.pending) {
    try { await command(session, 'STOP'); } catch { /* The controller lease also expires. */ }
  }
  session.closing = true;
  try { await session.reader.cancel(); } catch { /* Reader already closed. */ }
  try { await session.writer.close(); } catch { /* Device may be unplugged. */ }
  session.writer.releaseLock();
  try { await session.port.close(); } catch { /* Device may be unplugged. */ }
  if (link === session) {
    lightChannel?.postMessage({ type: 'status', connected: false, on: false });
    pendingLight = null;
    link = null;
    state = null;
    clearTimeout(updateTimer);
    stagedUpdate = false;
    refresh();
    message(text);
  }
}

get('connect').addEventListener('click', async () => {
  if (link) {
    await close(link, true);
    return;
  }
  connecting = true;
  refresh();
  try {
    const port = await serial.requestPort({ filters: [{ usbVendorId: 0x2e8a }] });
    await port.open({ baudRate: 115200 });
    const session = { port, reader: port.readable.getReader(), writer: port.writable.getWriter() };
    link = session;
    void read(session);
    await port.setSignals({ dataTerminalReady: true });
    fill(await command(session, 'GET'));
    session.heartbeat = setInterval(async () => {
      if (busy || session.pending || session.closing) return;
      try { await command(session, 'PING'); }
      catch { await close(session, false, 'Controller stopped responding. Reconnect USB.'); }
    }, 500);
    message('Controller ready.');
  } catch (error) {
    if (link) await close(link, false);
    message(error.name === 'NotFoundError' ? 'No USB device selected.' : error.message, error.name !== 'NotFoundError');
  } finally {
    connecting = false;
    refresh();
  }
});

function settingCommand() {
  const values = [...keys.map((key) => fields[key].valueAsNumber), Number(fields.strobe.checked)];
  if (fields.sweep.checked) values.push(...sweepKeys.map((key) => fields[key].valueAsNumber));
  return 'SET ' + values.join(' ');
}

let queuedStop = false;
let updateTimer;
let stagedUpdate = false;
let lastWheelUpdate = -Infinity;

function queueSettings() {
  clearTimeout(updateTimer);
  if (!link || !state) return;
  stagedUpdate = true;
  updateTimer = setTimeout(applyPending, 220);
}

function adjustWithWheel(event) {
  const input = event.target;
  if (!event.shiftKey || input.type !== 'number' || input.disabled ||
      !Object.hasOwn(wheelSteps, input.name)) return;
  const delta = event.deltaY || event.deltaX;
  if (!delta) return;
  event.preventDefault();

  const min = input.min === '' ? -Infinity : Number(input.min);
  const max = input.max === '' ? Infinity : Number(input.max);
  const value = input.valueAsNumber;
  const current = Number.isFinite(value) ? value : min;
  const isFrequency = input.name === 'frequency' || input.name === 'sweepEnd';
  const step = isFrequency && (current < 1 || (current === 1 && delta > 0))
    ? 0.05 : wheelSteps[input.name];
  const next = Math.max(min, Math.min(max, Number((current - Math.sign(delta) * step).toFixed(6))));
  if (next === value) return;
  input.value = next;
  if (input === fields.jogSpeed) {
    if (jogDirection) void sendJog();
    return;
  }
  plot();

  if (!link || !state) return;
  stagedUpdate = true;
  clearTimeout(updateTimer);
  const now = performance.now();
  const wait = Math.max(0, 50 - (now - lastWheelUpdate));
  const send = () => {
    lastWheelUpdate = performance.now();
    applyPending();
  };
  if (wait === 0) send();
  else updateTimer = setTimeout(send, wait);
}

function applyPending() {
  if (busy) return;
  if (!stagedUpdate) return;
  stagedUpdate = false;
  if (link && state && form.checkValidity()) void runAction('SET');
}
async function runAction(action) {
  const session = link;
  if (!session || busy) return;
  busy = true;
  refresh();
  try {
    // A heartbeat already on the wire must finish before sending another command.
    while (session.pending && !session.closing) await new Promise((resolve) => setTimeout(resolve, 10));
    if (queuedStop) action = 'STOP';
    if (action === 'SET' || action === 'START') await command(session, settingCommand());
    if (queuedStop) action = 'STOP';
    if (action !== 'SET') await command(session, action);
    message({ SET: 'Settings applied.', START: 'Motion started.', STOP: 'Motion stopped.',
      'LIGHT 1': 'Light pulsing at 100 Hz · 1 ms.', 'LIGHT 0': 'Light mode off.' }[action]);
  } catch (error) {
    message(error.message, true);
    if (error.message === 'No controller response.') await close(session, false, error.message);
  } finally {
    busy = false;
    const stopAgain = queuedStop && action !== 'STOP';
    queuedStop = false;
    refresh();
    if (action === 'STOP' || stopAgain) pendingLight = null;
    if (stopAgain) void runAction('STOP');
    else if (pendingLight !== null) {
      const on = pendingLight;
      pendingLight = null;
      requestLight(on);
    } else if (stagedUpdate) applyPending();
  }
}

async function sendJog() {
  if (!link || !state || link.closing || busy || link.pending || (!jogDirection && !jogDirty)) return;
  const speed = fields.jogSpeed.valueAsNumber;
  const direction = fields.jogSpeed.validity.valid ? jogDirection : 0;
  jogDirty = false;
  try {
    await command(link, `JOG ${direction ? direction * speed : 0}`);
  } catch (error) {
    holdJog(0, false);
    message(error.message, true);
  } finally {
    if (jogDirty) void sendJog();
    else if (!jogDirection) {
      clearInterval(jogTimer);
      jogTimer = undefined;
    }
  }
}

function holdJog(direction, send = true) {
  if ((!link || !state) && direction) return;
  if (direction === jogDirection) return;
  if (direction && !fields.jogSpeed.reportValidity()) return;
  jogDirection = direction;
  jogDirty = send;
  refresh();
  if (send) {
    if (jogTimer === undefined) jogTimer = setInterval(sendJog, 100);
    void sendJog();
  }
}

for (const [id, direction] of [['jog-negative', -1], ['jog-positive', 1]]) {
  const button = get(id);
  const release = () => { if (jogDirection === direction) holdJog(0); };
  button.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || !event.isPrimary) return;
    button.setPointerCapture(event.pointerId);
    holdJog(direction);
  });
  for (const name of ['pointerup', 'pointercancel', 'lostpointercapture', 'blur']) {
    button.addEventListener(name, release);
  }
  button.addEventListener('keydown', (event) => {
    if (event.key !== ' ' && event.key !== 'Enter') return;
    event.preventDefault();
    if (!event.repeat) holdJog(direction);
  });
  button.addEventListener('keyup', (event) => {
    if (event.key !== ' ' && event.key !== 'Enter') return;
    event.preventDefault();
    release();
  });
}
window.addEventListener('blur', () => holdJog(0));
document.addEventListener('visibilitychange', () => { if (document.hidden) holdJog(0); });

form.addEventListener('wheel', adjustWithWheel, { passive: false });
form.addEventListener('input', (event) => {
  if (event.target === fields.jogSpeed) {
    if (jogDirection) void sendJog();
    return;
  }
  refresh();
  plot();
  queueSettings();
});
form.addEventListener('submit', (event) => {
  event.preventDefault();
  clearTimeout(updateTimer);
  stagedUpdate = false;
  void runAction('SET');
});
get('start').addEventListener('click', () => { if (form.reportValidity()) void runAction('START'); });
get('stop').addEventListener('click', () => {
  holdJog(0, false);
  if (busy) queuedStop = true;
  else void runAction('STOP');
});
get('presets').addEventListener('click', (event) => {
  if (event.target.dataset.phase === undefined) return;
  fields.phase.value = event.target.dataset.phase;
  plot();
  queueSettings();
});
new ResizeObserver(plot).observe(canvas);
if (!serial) message('Open this page in desktop Chrome or Edge to use Web Serial.', true);
refresh();
plot();

