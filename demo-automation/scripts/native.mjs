// Native Windows input through user32: the real OS cursor moves and real clicks/keys are sent.
import koffi from 'koffi';

const user32 = koffi.load('user32.dll');

const POINT = koffi.struct('POINT', { x: 'int32', y: 'int32' });
const SetProcessDpiAwarenessContext = user32.func('bool __stdcall SetProcessDpiAwarenessContext(intptr_t value)');
const SetCursorPos = user32.func('bool __stdcall SetCursorPos(int x, int y)');
const GetCursorPos = user32.func('bool __stdcall GetCursorPos(_Out_ POINT *p)');
const mouse_event = user32.func('void __stdcall mouse_event(uint32 flags, uint32 dx, uint32 dy, int32 data, uintptr_t extra)');
const keybd_event = user32.func('void __stdcall keybd_event(uint8 vk, uint8 scan, uint32 flags, uintptr_t extra)');
const VkKeyScanW = user32.func('int16 __stdcall VkKeyScanW(uint16 ch)');
const GetForegroundWindow = user32.func('void * __stdcall GetForegroundWindow()');
const SetForegroundWindow = user32.func('bool __stdcall SetForegroundWindow(void *hwnd)');
const ShowWindow = user32.func('bool __stdcall ShowWindow(void *hwnd, int cmd)');
const IsWindowVisible = user32.func('bool __stdcall IsWindowVisible(void *hwnd)');
const FindWindowExW = user32.func('void * __stdcall FindWindowExW(void *parent, void *after, str16 cls, str16 title)');
const GetWindowTextW = user32.func('int __stdcall GetWindowTextW(void *hwnd, _Out_ uint16_t *buf, int max)');
const GetSystemMetrics = user32.func('int __stdcall GetSystemMetrics(int index)');

// Per-monitor DPI awareness V2: all coordinates below are physical screen pixels.
SetProcessDpiAwarenessContext(-4);

const MOUSE = { LEFTDOWN: 0x02, LEFTUP: 0x04, WHEEL: 0x0800 };
const KEY = { UP: 0x02, SHIFT: 0x10, MENU: 0x12 };

export const screenSize = () => ({ width: GetSystemMetrics(0), height: GetSystemMetrics(1) });

export function cursor() {
  const p = {};
  GetCursorPos(p);
  return { x: p.x, y: p.y };
}

export const moveTo = (x, y) => SetCursorPos(Math.round(x), Math.round(y));
export const leftDown = () => mouse_event(MOUSE.LEFTDOWN, 0, 0, 0, 0);
export const leftUp = () => mouse_event(MOUSE.LEFTUP, 0, 0, 0, 0);
export const wheel = (delta) => mouse_event(MOUSE.WHEEL, 0, 0, Math.round(delta), 0);

export function keyChar(ch) {
  const scan = VkKeyScanW(ch.charCodeAt(0));
  if (scan === -1) throw new Error(`No key mapping for ${JSON.stringify(ch)}`);
  const vk = scan & 0xff;
  const shift = (scan >> 8) & 1;
  if (shift) keybd_event(KEY.SHIFT, 0, 0, 0);
  keybd_event(vk, 0, 0, 0);
  keybd_event(vk, 0, KEY.UP, 0);
  if (shift) keybd_event(KEY.SHIFT, 0, KEY.UP, 0);
}

export function keyVk(vk, modifiers = []) {
  for (const m of modifiers) keybd_event(m, 0, 0, 0);
  keybd_event(vk, 0, 0, 0);
  keybd_event(vk, 0, KEY.UP, 0);
  for (const m of [...modifiers].reverse()) keybd_event(m, 0, KEY.UP, 0);
}
export const VK = { ESCAPE: 0x1b, BACK: 0x08, CONTROL: 0x11, A: 0x41, K: 0x4b, F11: 0x7a };

export function windowTitle(hwnd) {
  if (!hwnd) return '';
  const buf = new Uint16Array(512);
  const n = GetWindowTextW(hwnd, buf, 512);
  return String.fromCharCode(...buf.slice(0, n));
}

export const foregroundTitle = () => windowTitle(GetForegroundWindow());
// Edge writes "Microsoft​Edge" in window titles.
export const isEdgeTitle = (title) => title.replace(/​/g, '').endsWith('Microsoft Edge');

// Top-level visible Chromium-family windows (Edge uses class Chrome_WidgetWin_1).
export function edgeWindows() {
  const found = [];
  let hwnd = null;
  for (let i = 0; i < 2000; i++) {
    hwnd = FindWindowExW(null, hwnd, 'Chrome_WidgetWin_1', null);
    if (!hwnd) break;
    const title = windowTitle(hwnd);
    if (IsWindowVisible(hwnd) && isEdgeTitle(title)) found.push({ hwnd, title });
  }
  return found;
}

// Windows blocks focus stealing unless the caller just produced input; a tapped Alt satisfies that.
export function focusWindow(hwnd) {
  ShowWindow(hwnd, 5); // SW_SHOW: never alters the full-screen state
  keybd_event(KEY.MENU, 0, 0, 0);
  keybd_event(KEY.MENU, 0, KEY.UP, 0);
  return SetForegroundWindow(hwnd);
}
