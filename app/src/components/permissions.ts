import type { Ctx } from "../ctx";
import { type Os, type PermState, type Permissions, openSystemSettings, permissionStatus, requestScreenRecording } from "../tauri/platform";
import { MicError, micError } from "../audio/mic";
import { $, html } from "../lib/html";
import type { Raw } from "../lib/html";

export interface PermRow {
  key: "screen" | "mic";
  title: string;
  state: PermState;
  why: string;
  action: string; // button label, "" for none
  fix: string; // what to do when blocked
}

/** What each permission is for, in plain words, and what the person can do about it on their system. */
export function permissionRows(p: Permissions): PermRow[] {
  const rows: PermRow[] = [];
  if (p.screen_recording !== "not_needed") {
    rows.push({
      key: "screen", title: "Screen Recording", state: p.screen_recording,
      why: "Used only when you press Capture, to read a coding problem from one window. TrueAI never records or watches your screen. macOS asks you to allow this, and may ask you to quit and reopen TrueAI after you do.",
      action: p.screen_recording === "granted" ? "" : "Allow screen capture",
      fix: "Open System Settings, Privacy and Security, Screen & System Audio Recording, turn TrueAI on, then reopen TrueAI.",
    });
  }
  rows.push({
    key: "mic", title: "Microphone", state: p.microphone,
    why: p.os === "macos"
      ? "Your voice goes to speech-to-text so TrueAI can hear your answers in a mock interview. It isn't stored. macOS asks the first time."
      : "Your voice goes to speech-to-text so TrueAI can hear your answers in a mock interview. It isn't stored. If Windows blocks it, allow desktop apps under Settings, Privacy, Microphone.",
    action: p.microphone === "granted" ? "" : p.microphone === "denied" ? "Open privacy settings" : "Allow microphone",
    fix: p.os === "macos" ? "Open System Settings, Privacy and Security, Microphone, and turn TrueAI on." : "Open Settings, Privacy, Microphone, and turn on access for desktop apps.",
  });
  return rows;
}

const WORD: Record<PermState, string> = { granted: "Allowed", denied: "Blocked", unknown: "Not asked yet", not_needed: "Not needed" };

export function permissionsHtml(rows: PermRow[]): Raw {
  if (!rows.length) return html``;
  return html`<ul class="perms">${rows.map((r) => html`<li class="perm" data-perm="${r.key}">
    <div class="perm-head"><strong>${r.title}</strong><span class="${r.state === "granted" ? "ok small" : r.state === "denied" ? "small err" : "small muted"}">${WORD[r.state]}</span></div>
    <p class="small muted" style="margin:4px 0 0">${r.why}</p>
    ${r.state === "denied" ? html`<p class="small" style="margin:6px 0 0;color:var(--ochre)">${r.fix}</p>` : ""}
    ${r.action ? html`<button type="button" class="btn" data-perm-act="${r.key}" style="margin-top:10px;min-height:44px">${r.action}</button>` : ""}
    <p class="small" role="status" data-perm-msg="${r.key}" style="margin:6px 0 0"></p></li>`)}</ul>`;
}

/** Fills `host` with the permission rows and wires their buttons. Returns a refresh function. */
export async function mountPermissions(host: HTMLElement, ctx: Ctx): Promise<() => Promise<void>> {
  void ctx;
  const refresh = async () => {
    const p = await permissionStatus();
    host.innerHTML = permissionsHtml(permissionRows(p)).value;
    host.querySelectorAll<HTMLElement>("[data-perm-act]").forEach((btn) => btn.addEventListener("click", () => void act(btn.dataset.permAct as "screen" | "mic", p.os, host, refresh)));
  };
  await refresh();
  return refresh;
}

async function act(key: "screen" | "mic", os: Os, host: HTMLElement, refresh: () => Promise<void>) {
  const msg = $(host, `[data-perm-msg="${key}"]`);
  msg.className = "small muted";
  msg.textContent = "";
  try {
    if (key === "screen") {
      const granted = await requestScreenRecording();
      if (!granted) {
        msg.textContent = "Now allow TrueAI in System Settings. If it isn't listed yet, press Capture once.";
        await openSystemSettings(os, "screen-recording");
        return;
      }
    } else {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: true });
        s.getTracks().forEach((t) => t.stop()); // only asking: nothing is listened to
      } catch (e) {
        const err = micError(e);
        msg.className = "small err";
        msg.textContent = err.message;
        if (err.problem === "denied") await openSystemSettings(os, "microphone");
        return;
      }
    }
    await refresh();
  } catch (e) {
    msg.className = "small err";
    msg.textContent = e instanceof MicError ? e.message : "That didn't work. Try again, or change it in your system settings.";
  }
}
