// Everything that talks to the desktop shell lives here, each with a harmless fallback in a plain browser
// (development and screenshots), so the screens never need to know which one they run in.
import { inTauri } from "../lib/transport";

export type Os = "macos" | "windows" | "linux" | "unknown";
export type PermState = "granted" | "denied" | "unknown" | "not_needed";
export interface Permissions {
  os: Os;
  screen_recording: PermState;
  microphone: PermState;
}

export function guessOs(): Os {
  const ua = navigator.userAgent;
  if (/Mac/i.test(ua)) return "macos";
  if (/Windows/i.test(ua)) return "windows";
  if (/Linux/i.test(ua)) return "linux";
  return "unknown";
}

export async function permissionStatus(): Promise<Permissions> {
  if (inTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    const os = await invoke<Omit<Permissions, "microphone">>("permission_status");
    return { ...os, microphone: await micState() };
  }
  const os = guessOs();
  return { os, screen_recording: os === "macos" ? "unknown" : "not_needed", microphone: await micState() };
}

export async function micState(): Promise<PermState> {
  try {
    const s = await navigator.permissions.query({ name: "microphone" as PermissionName });
    return s.state === "granted" ? "granted" : s.state === "denied" ? "denied" : "unknown";
  } catch {
    return "unknown";
  }
}

/** macOS shows its own Screen Recording prompt the first time an app asks. Returns whether it is allowed now. */
export async function requestScreenRecording(): Promise<boolean> {
  if (!inTauri()) return false;
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<boolean>("request_screen_recording");
}

/** Opens Stripe's payment page in the person's own browser (never inside TrueAI's window). The shell checks the
 * address itself; in a plain browser (development) it opens a new tab. */
export async function openCheckout(url: string): Promise<{ ok: boolean; message: string }> {
  try {
    if (inTauri()) {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("open_checkout_url", { url });
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
    return { ok: true, message: "" };
  } catch (e) {
    return { ok: false, message: typeof e === "string" ? e : "TrueAI couldn't open your browser. Copy the link below and open it yourself." };
  }
}

export type SettingsPane = "screen-recording" | "microphone";
const SETTINGS_URL: Record<Os, Record<SettingsPane, string>> = {
  macos: {
    "screen-recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    microphone: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
  },
  windows: { "screen-recording": "ms-settings:privacy", microphone: "ms-settings:privacy-microphone" },
  linux: { "screen-recording": "", microphone: "" },
  unknown: { "screen-recording": "", microphone: "" },
};

export async function openSystemSettings(os: Os, pane: SettingsPane): Promise<boolean> {
  const url = SETTINGS_URL[os][pane];
  if (!url || !inTauri()) return false;
  const { openUrl } = await import("@tauri-apps/plugin-opener");
  await openUrl(url);
  return true;
}

// ---- the live panel's window ----
let saved: { w: number; h: number } | null = null;

export async function shrinkToPanel(): Promise<void> {
  if (!inTauri()) return;
  const { getCurrentWindow, LogicalSize } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  const size = (await win.innerSize()).toLogical(await win.scaleFactor());
  saved ??= { w: size.width, h: size.height };
  await win.setMinSize(new LogicalSize(360, 560));
  await win.setSize(new LogicalSize(420, 820));
}

export async function restoreWindow(): Promise<void> {
  if (!inTauri() || !saved) return;
  const { getCurrentWindow, LogicalSize } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  await win.setSize(new LogicalSize(saved.w, saved.h));
  await win.setMinSize(new LogicalSize(360, 560));
  saved = null;
}

export async function setKeepOnTop(on: boolean): Promise<void> {
  if (!inTauri()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().setAlwaysOnTop(on);
}

// ---- the capture hotkey (only while a live session is running) ----
export async function registerHotkey(accelerator: string, onPress: () => void): Promise<{ ok: boolean; message: string }> {
  if (!inTauri()) return { ok: false, message: "" };
  try {
    const { register } = await import("@tauri-apps/plugin-global-shortcut");
    await register(accelerator, (e) => {
      if (e.state === "Pressed") onPress();
    });
    return { ok: true, message: "" };
  } catch {
    return { ok: false, message: `The shortcut ${prettyKeys(accelerator)} is already used by another app. Use the Capture button instead.` };
  }
}

export async function unregisterHotkey(accelerator: string): Promise<void> {
  if (!inTauri()) return;
  try {
    const { unregister } = await import("@tauri-apps/plugin-global-shortcut");
    await unregister(accelerator);
  } catch {
    /* it was not registered: nothing to undo */
  }
}

export function prettyKeys(accel: string, os: Os = guessOs()): string {
  return accel
    .split("+")
    .map((k) => (k === "CommandOrControl" ? (os === "macos" ? "Cmd" : "Ctrl") : k === "Command" ? "Cmd" : k))
    .join("+");
}
