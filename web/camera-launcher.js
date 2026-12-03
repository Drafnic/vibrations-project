import { chooseCapture, preferredCameraKey } from './camera-devices.js';

const media = navigator.mediaDevices;
const button = document.querySelector('#open-camera');
const status = document.querySelector('#camera-status');
let preview, detected = '', lastAttempt = '';

function openPreview(manual) {
  if (preview && !preview.closed) {
    if (manual) preview.focus();
    return;
  }
  preview = window.open('camera.html', 'vibration-camera-preview', 'popup,width=920,height=640');
  status.textContent = preview ? 'Camera preview opened.' : 'Preview was blocked. Click Open camera preview.';
}

async function checkCapture() {
  if (document.hidden) return;
  try {
    const cameras = (await media.enumerateDevices()).filter(({ kind }) => kind === 'videoinput');
    const preferred = localStorage.getItem(preferredCameraKey);
    const device = chooseCapture(cameras, preferred);
    detected = device?.deviceId || '';
    if (preview && !preview.closed) return;
    if (!detected) {
      lastAttempt = '';
      status.textContent = cameras.length ? 'Open the preview to select the capture card.' : 'Waiting for a video input.';
    } else if (detected !== lastAttempt) {
      lastAttempt = detected;
      openPreview(false);
    }
  } catch {
    status.textContent = 'Open the preview to check available video inputs.';
  }
}

button.addEventListener('click', () => openPreview(true));
if (media?.enumerateDevices) {
  void checkCapture();
  media.addEventListener('devicechange', checkCapture);
  document.addEventListener('visibilitychange', checkCapture);
} else {
  status.textContent = 'Camera access requires a browser with local media support.';
}
