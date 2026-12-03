import { createCompositor } from './camera-compositor.js?v=black-level';
import { captureName, chooseCapture, preferredCameraKey } from './camera-devices.js';

const media = navigator.mediaDevices;
const video = document.querySelector('video');
const canvas = document.querySelector('.camera-frame canvas');
const composite = createCompositor(canvas);
const rawStream = document.querySelector('#raw-stream');
const clearStack = document.querySelector('#clear-stack');
const blackLevel = document.querySelector('#black-level');
const blackLevelValue = document.querySelector('#black-level-value');
const savedBlackLevel = localStorage.getItem('vibration.blackLevel');
if (savedBlackLevel !== null) blackLevel.value = savedBlackLevel;
blackLevelValue.value = blackLevel.value;

blackLevel.addEventListener('input', () => {
  blackLevelValue.value = blackLevel.value;
  localStorage.setItem('vibration.blackLevel', blackLevel.value);
});
clearStack.addEventListener('click', () => composite.clear());
const select = document.querySelector('#camera-device');
const status = document.querySelector('#preview-status');
let stream, frameId, generation = 0, busy = false, hadFrame = false, waiting = false;
let selected = localStorage.getItem(preferredCameraKey) || '';

const lightButton = document.querySelector('#preview-light');
const lightChannel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('vibration-light') : null;
let lightOn = false;
let lightStatusTimer;
function updateLightButton(connected) {
  lightButton.disabled = !connected;
  lightButton.textContent = lightOn ? 'Light off' : 'Light on';
  lightButton.title = connected ? 'Pulse HE at 100 Hz with a 1 ms pulse width' : 'Connect the Pico in the control panel';
  lightButton.setAttribute('aria-pressed', String(lightOn));
}
lightChannel?.addEventListener('message', ({ data }) => {
  if (data?.type !== 'status') return;
  lightOn = data.connected && data.on;
  updateLightButton(data.connected);
  clearTimeout(lightStatusTimer);
  if (data.connected) {
    lightStatusTimer = setTimeout(() => { lightOn = false; updateLightButton(false); }, 2200);
  }
});
lightButton.addEventListener('click', () => lightChannel?.postMessage({ type: 'set', on: !lightOn }));
lightChannel?.postMessage({ type: 'status-request' });

function liveStatus() {
  status.textContent = rawStream.checked
    ? 'Live · raw stream.'
    : 'Live · stacking frames with a black mask.';
}

function updateView() {
  const raw = rawStream.checked;
  canvas.hidden = raw;
  video.classList.toggle('raw-visible', raw);
  video.setAttribute('aria-hidden', String(!raw));
  blackLevel.disabled = raw;
  clearStack.disabled = raw;
  if (hadFrame) liveStatus();
}

rawStream.addEventListener('change', updateView);
updateView();

function stopCapture() {
  hadFrame = false;
  ++generation;
  if (frameId !== undefined) {
    if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(frameId);
    else cancelAnimationFrame(frameId);
  }
  frameId = undefined;
  stream?.getTracks().forEach((track) => track.stop());
  stream = undefined;
  video.srcObject = null;
}

function showFrames(active) {
  let lastTime = -1;
  function render() {
    if (active !== generation) return;
    if (video.readyState >= 2 && (video.requestVideoFrameCallback || video.currentTime !== lastTime)) {
      lastTime = video.currentTime;
      if (video.videoWidth && video.videoHeight) {
        if (!rawStream.checked) composite(video, blackLevel.valueAsNumber);
        if (!hadFrame) {
          hadFrame = true;
          liveStatus();
        }
      }
    }
    frameId = video.requestVideoFrameCallback
      ? video.requestVideoFrameCallback(render)
      : requestAnimationFrame(render);
  }
  render();
}

async function cameraList() {
  return (await media.enumerateDevices()).filter(({ kind }) => kind === 'videoinput');
}

function showInputs(cameras, track) {
  select.replaceChildren();
  for (const [index, camera] of cameras.entries()) {
    if (camera.deviceId) select.add(new Option(camera.label || `Video input ${index + 1}`, camera.deviceId));
  }
  select.value = track.getSettings().deviceId || selected;
  select.disabled = select.options.length < 2;
}

async function startCapture(requested = '') {
  if (busy) return;
  busy = true;
  stopCapture();
  const active = generation;
  const videoOptions = { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 60 } };
  const request = (id) => media.getUserMedia({
    audio: false,
    video: id ? { ...videoOptions, deviceId: { exact: id } } : videoOptions,
  });
  status.textContent = 'Connecting to video input.';
  try {
    let cameras = await cameraList();
    let device = requested || chooseCapture(cameras, selected)?.deviceId;
    // Wait for a previously selected card rather than opening a different source.
    if (!device && selected && cameras.some(({ label }) => label)) {
      throw new DOMException('Waiting for the selected capture card.', 'NotFoundError');
    }
    let opened = await request(device || selected);
    if (active !== generation) {
      opened.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = opened;
    cameras = await cameraList();
    if (active !== generation) return;
    if (!device && !selected && !requested) {
      const preferred = chooseCapture(cameras);
      const openedId = stream.getVideoTracks()[0].getSettings().deviceId;
      if (preferred && preferred.deviceId !== openedId) {
        stream.getTracks().forEach((track) => track.stop());
        opened = await request(preferred.deviceId);
        if (active !== generation) {
          opened.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = opened;
      }
    }
    const track = stream.getVideoTracks()[0];
    if (requested || captureName.test(track.label)) {
      selected = track.getSettings().deviceId;
      if (selected) localStorage.setItem(preferredCameraKey, selected);
    }
    showInputs(cameras, track);
    track.addEventListener('ended', () => {
      if (generation !== active) return;
      stopCapture();
      waiting = true;
      status.textContent = 'Capture disconnected. Waiting for the card to return.';
    });
    video.srcObject = stream;
    await video.play();
    if (active !== generation) return;
    waiting = false;
    hadFrame = false;
    status.textContent = 'Waiting for video frames.';
    showFrames(active);
  } catch (error) {
    if (active !== generation) return;
    stopCapture();
    waiting = error.name === 'NotFoundError' || error.name === 'OverconstrainedError';
    if (waiting) {
      status.textContent = selected ? 'Waiting for the selected capture card.' : 'No video input found. Connect the USB capture card.';
      const cameras = await cameraList().catch(() => []);
      select.replaceChildren(new Option('Choose another video input', ''));
      for (const camera of cameras) {
        if (camera.deviceId) select.add(new Option(camera.label || 'Video input', camera.deviceId));
      }
      select.disabled = select.options.length < 2;
    } else {
      status.textContent = error.name === 'NotAllowedError'
        ? 'Camera access is blocked. Allow access in the browser, then reload this window.'
        : `Could not open the video input. ${error.message}`;
    }
  } finally {
    busy = false;
  }
}

select.addEventListener('change', () => {
  if (select.value) void startCapture(select.value);
});
window.addEventListener('pagehide', stopCapture);
if (media?.getUserMedia) {
  media.addEventListener('devicechange', async () => {
    if (waiting) {
      void startCapture();
      return;
    }
    if (!stream || busy) return;
    const current = stream;
    const cameras = await cameraList().catch(() => null);
    if (!cameras || current !== stream || busy) return;
    const track = stream.getVideoTracks()[0];
    const capture = chooseCapture(cameras);
    if (!selected && capture && capture.deviceId !== track.getSettings().deviceId) {
      void startCapture(capture.deviceId);
    } else {
      showInputs(cameras, track);
    }
  });
  window.addEventListener('focus', () => { if (waiting) void startCapture(); });
  void startCapture();
} else {
  status.textContent = 'Open the preview from localhost in a browser that supports camera access.';
}
