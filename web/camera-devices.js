export const preferredCameraKey = 'vibration.captureDevice';
export const captureName = /capture|cam link|hdmi|usb video|usb3?\.0 video|uvc/i;

export function chooseCapture(cameras, saved = '') {
  if (saved) {
    const remembered = cameras.find((camera) => camera.deviceId === saved);
    if (remembered) return remembered;
  }
  return cameras.find((camera) => captureName.test(camera.label));
}
