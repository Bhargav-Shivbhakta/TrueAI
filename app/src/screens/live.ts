import type { Ctx } from "../ctx";
import { qtypeLabel, renderPoints } from "../components/answer";
import { mountCodeHelp } from "../components/code-help";
import { confirmDialog } from "../components/dialogs";
import { hoursLeftLabel, secondsLabel } from "../lib/format";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";
import { clock } from "../state/mock";
import { setPinned, showWaiting } from "../state/live";
import { registerHotkey, restoreWindow, setKeepOnTop, shrinkToPanel, unregisterHotkey } from "../tauri/platform";
import { inTauri } from "../lib/transport";

export const live = (ctx: Ctx): Screen => async (root) => {
  if (ctx.live.get().phase === "idle" || ctx.live.get().phase === "ended") {
    // Opened without a session (a bookmark, a reload): live mode is only reachable through the consent screen.
    ctx.go("consent");
    return;
  }
  await shrinkToPanel();
  const startedAt = Date.now();
  let view: "answer" | "code" = "answer";
  const demoBanner = ctx.hello.demo
    ? html`<div class="demo-note small" role="note">Demo mode: the interviewer is scripted. Nothing is listened to.</div>`
    : "";
  root.innerHTML = html`<div class="panel">
  <header class="panel-top">
    <span style="display:flex;align-items:center;gap:10px;min-width:0"><span class="mark">TrueAI</span><h1 class="sr">TrueAI live panel</h1>
      <span class="small muted"><span aria-hidden="true" class="dot-static"></span><span id="state">Listening</span>, <span id="timer">0:00</span></span></span>
    <button type="button" class="end" id="end">End</button>
  </header>
  ${demoBanner}
  <div role="status" id="banner" class="banner" hidden></div>
  <section aria-label="Latest from the call" tabindex="0" class="ask" id="ask"></section>
  <section aria-label="Suggested answer" tabindex="0" class="answer" id="answer"></section>
  <section aria-label="Help with code" class="codeview" id="codeview" hidden></section>
  <p class="sr" role="status" id="announce"></p>
  <footer class="panel-foot">
    <div class="ctls"><button type="button" class="ctl" id="shorter">Shorter</button><button type="button" class="ctl" id="detail">More detail</button><button type="button" class="ctl" id="pin" aria-pressed="false">Keep on screen</button></div>
    <div class="ctls"><button type="button" class="ctl" id="code" aria-pressed="false">Help with code</button><button type="button" class="ctl" id="pause" aria-pressed="false">Pause listening</button></div>
    <div class="small muted" style="text-align:center;font-size:12px"><button type="button" class="linkbtn" data-open-hours id="hours-left"></button>. Visible in screen shares.</div>
  </footer>
</div>`.value;

  const code = mountCodeHelp($(root, "#codeview"), ctx);
  const q = (id: string) => $<HTMLElement>(root, id);

  const renderAll = () => {
    const s = ctx.live.get();
    const askEl = q("#ask");
    askEl.innerHTML = s.question
      ? html`<div class="small muted">Interviewer asked</div><p class="serif" style="margin:4px 0 0;font-size:19px;line-height:1.35;font-style:italic">“${s.question.text}”</p>`.value
      : html`<div class="small muted">Interviewer asked</div><p class="muted" style="margin:4px 0 0">Waiting for the first question. TrueAI answers only questions it hears.</p>`.value;
    const a = s.answer;
    let body;
    if (!a) {
      body = html`<p class="muted" style="margin:0">Answers appear here, as short points with where each one comes from.</p>`;
    } else {
      const meta = a.done
        ? `${qtypeLabel(s.question?.qtype ?? "")}.${a.firstTokenS != null ? ` Started in ${secondsLabel(a.firstTokenS)}.` : ""}`
        : "Writing the answer…";
      body = html`<div class="small muted">${meta}</div>${renderPoints(a.points)}`;
    }
    const waiting = s.waiting ? html`<button type="button" class="ctl" id="show-new" style="margin-bottom:8px">New answer ready. Show it</button>` : "";
    q("#answer").innerHTML = html`${waiting}${body}`.value;
    root.querySelector("#show-new")?.addEventListener("click", () => ctx.live.update(showWaiting));
    const b = q("#banner");
    b.hidden = !s.banner;
    b.textContent = s.banner?.message ?? "";
    q("#state").textContent = s.phase === "paused" ? "Paused" : "Listening";
    q("#pause").setAttribute("aria-pressed", String(s.phase === "paused"));
    q("#pin").setAttribute("aria-pressed", String(s.pinned));
    const busy = !!a && !a.done;
    (q("#shorter") as HTMLButtonElement).disabled = !a || busy;
    (q("#detail") as HTMLButtonElement).disabled = !a || busy;
    q("#hours-left").textContent = s.hoursLeft != null ? hoursLeftLabel(s.hoursLeft) : "Hours left";
    if (s.phase === "ended") finish();
  };
  let lastDone = -1;
  const unsub = ctx.live.subscribe((s) => {
    const keepFocus = document.activeElement;
    renderAll();
    if (document.activeElement !== keepFocus && keepFocus instanceof HTMLElement && root.contains(keepFocus)) keepFocus.focus();
    if (s.answer?.done && s.answer.id !== lastDone) {
      lastDone = s.answer.id;
      q("#announce").textContent = "New answer ready.";
    }
  });
  renderAll();

  const tick = setInterval(() => {
    q("#timer").textContent = clock((Date.now() - startedAt) / 1000);
  }, 1000);

  const setView = (v: "answer" | "code") => {
    view = v;
    q("#answer").hidden = v === "code";
    q("#ask").hidden = v === "code";
    q("#codeview").hidden = v !== "code";
    q("#code").setAttribute("aria-pressed", String(v === "code"));
  };
  q("#code").addEventListener("click", () => {
    setView(view === "code" ? "answer" : "code");
    // The coding view sits above the toolbar: move focus into it, or Tab would leave the panel from here.
    if (view === "code") code.focusFirst();
  });
  q("#pin").addEventListener("click", () => {
    const pinned = !ctx.live.get().pinned;
    ctx.live.update((s) => setPinned(s, pinned));
    void setKeepOnTop(pinned);
  });
  q("#pause").addEventListener("click", () => void ctx.bridge.request("live.pause", { paused: ctx.live.get().phase !== "paused" }).catch(showError));
  q("#shorter").addEventListener("click", () => void ctx.bridge.request("live.refine", { mode: "shorter" }, 0).catch(showError));
  q("#detail").addEventListener("click", () => void ctx.bridge.request("live.refine", { mode: "detail" }, 0).catch(showError));
  function showError(e: unknown) {
    ctx.live.update((s) => ({ ...s, banner: { kind: "error", message: (e as Error).message } }));
  }

  let ending = false;
  q("#end").addEventListener("click", async () => {
    if (ending) return;
    const ok = await confirmDialog({ title: "End this session?", message: "Hours stop counting and you get a debrief. You can't resume it.", confirm: "End session", danger: true });
    if (!ok) return;
    ending = true;
    try {
      await ctx.bridge.request("live.stop");
    } catch (e) {
      ending = false;
      showError(e);
    }
  });
  function finish() {
    const ended = ctx.live.get().ended;
    if (!ended) return;
    if (ended.reason === "hours") ctx.toast("Your hours ran out, so the session ended.", "info");
    if (!ended.usageReported) ctx.toast("The session ended, but we couldn't reach TrueAI to count the hours. They're sent next time you're online.", "info");
    ctx.go(`debrief/${ended.sessionId}`);
  }

  // The global hotkey exists only while this screen is open, i.e. only during a consented session.
  const onHotkey = () => {
    if (inTauri()) void import("@tauri-apps/api/window").then((m) => m.getCurrentWindow().setFocus());
    setView("code");
    void code.capture();
  };
  const reg = await registerHotkey(ctx.hello.hotkey, onHotkey);
  if (!reg.ok && reg.message) {
    ctx.live.update((s) => ({ ...s, banner: { kind: "hotkey", message: reg.message } }));
  }
  const localKey = (e: KeyboardEvent) => {
    const accel = ctx.hello.hotkey.toLowerCase();
    if (!inTauri() && e.shiftKey && (e.ctrlKey || e.metaKey) && e.code === "Space" && accel.includes("shift")) {
      e.preventDefault();
      onHotkey();
    }
  };
  document.addEventListener("keydown", localKey);

  return () => {
    clearInterval(tick);
    unsub();
    code.destroy();
    document.removeEventListener("keydown", localKey);
    void unregisterHotkey(ctx.hello.hotkey);
    void setKeepOnTop(false);
    void restoreWindow();
  };
};
