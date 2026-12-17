import type { Ctx } from "../ctx";
import { pageShell, problem } from "../components/chrome";
import { MicError } from "../audio/mic";
import { type AvatarHandle, createAvatar, webglAvailable } from "../avatar/avatar";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";
import { clock, wordAt } from "../state/mock";
import { minutesLeftLabel } from "../lib/format";
import { closeDevices, devices } from "./mock-session";

/** The mock interview itself: the AI interviewer's card, live captions, a timer, your own (optional) camera preview. */
export const mockRun = (ctx: Ctx): Screen => (root) => {
  const s0 = ctx.mock.get();
  const maybeDevs = devices();
  if (s0.phase !== "running" || !s0.persona || !maybeDevs) {
    root.innerHTML = pageShell(ctx, problem("There's no interview running", "Start one from the setup page.",
      html`<a class="btn go" href="#/mock/setup">Set up a mock interview</a> <a class="btn" href="#/home">Back to home</a>`)).value;
    return;
  }
  const p = s0.persona;
  const devs = maybeDevs;
  const useAvatar = webglAvailable();
  root.innerHTML = pageShell(ctx, html`<h1 class="sr-only">Mock interview with ${p.name}</h1><section class="mock" aria-label="Mock interview">
  <div class="mock-main">
    <div class="interviewer ${useAvatar ? "" : "static"}" id="card">
      <div class="stage" id="stage" ${useAvatar ? html`aria-hidden="true"` : ""}>
        ${useAvatar ? "" : html`<canvas id="wave" width="320" height="96" aria-hidden="true"></canvas>`}
      </div>
      <div class="who"><strong>${p.name}</strong><span class="muted small"> · ${p.role}</span>
        <span class="ai-tag">AI interviewer</span></div>
      <p class="small muted" id="who-state">Getting ready</p>
    </div>
    <div class="captions" id="captions" aria-label="What the interviewer is saying">
      <p class="cap" id="cap-text"></p>
      <p class="small muted" id="heard"></p>
    </div>
    <div class="sr-only" id="cap-live" aria-live="polite"></div>
  </div>
  <aside class="mock-side">
    <div class="timer"><span class="small muted">Time left</span><strong id="time" aria-hidden="true">${clock(s0.remaining)}</strong>
      <span class="sr-only" id="time-sr" role="timer"></span></div>
    <p class="small muted" id="qn"></p>
    ${s0.demo ? html`<p class="demo-note small">Demo mode: the interviewer is scripted and silent. Read along on screen.</p>` : ""}
    <div class="selfcam">
      <video id="cam" class="cam" playsinline muted hidden aria-label="Your camera preview"></video>
      <button type="button" class="btn" id="cam-btn" aria-pressed="false">Show my camera</button>
      <p class="small muted" id="cam-note">Only you see this. It's never recorded or sent anywhere.</p>
      <p class="small err" id="cam-err" role="alert"></p>
    </div>
    <p class="small muted" id="voice-note"></p>
    <button type="button" class="btn danger" id="end">End interview</button>
  </aside>
</section>`, { back: false }).value;

  const cap = $(root, "#cap-text");
  const live = $(root, "#cap-live");
  const stateEl = $(root, "#who-state");
  let avatar: AvatarHandle | null = null;
  let disposed = false;
  let speakStart = 0;
  let lastSeq = -1;
  let raf = 0;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (useAvatar) {
    void createAvatar($(root, "#stage"), p.avatar).then(async (a) => {
      if (disposed) { a?.dispose(); return; }
      if (!a) { fallBack(); return; }
      avatar = a;
      await a.attach(devs.audio.stream);
      devs.audio.setMonitor(false);
    });
  } else {
    devs.audio.setMonitor(true);
  }
  function fallBack(): void {
    $(root, "#card").classList.add("static");
    $(root, "#stage").innerHTML = `<canvas id="wave" width="320" height="96" aria-hidden="true"></canvas>`;
    $(root, "#stage").removeAttribute("aria-hidden");
    devs.audio.setMonitor(true);
    draw();
  }

  function renderCaption(): void {
    const c = ctx.mock.get().caption;
    if (!c) return;
    if (c.seq !== lastSeq) {
      lastSeq = c.seq;
      // A screen reader reads the caption only when there is no voice to hear (demo mode, or the voice failed):
      // otherwise it would talk over the interviewer.
      const s = ctx.mock.get();
      if (s.demo || s.voiceNote) live.textContent = c.text;
    }
    const idx = c.words.length ? wordAt(c.words, (performance.now() - speakStart) / 1000) : -1;
    if (!c.words.length) { cap.textContent = c.text; return; }
    cap.replaceChildren(...c.words.map((w, i) => {
      const span = document.createElement("span");
      span.textContent = w.word + " ";
      if (i === idx && ctx.mock.get().speaking) span.className = "now";
      return span;
    }));
  }

  let wasSpeaking = false;
  let wasListening = false;
  let ending = false;
  function paint(): void {
    const s = ctx.mock.get();
    if (s.speaking && !wasSpeaking) speakStart = performance.now();
    wasSpeaking = s.speaking;
    // "Your turn" is said once, after the interviewer has finished speaking.
    if (s.listening && !wasListening && !(s.demo || s.voiceNote)) live.textContent = "Your turn.";
    wasListening = s.listening;
    if (!ending) stateEl.textContent = s.speaking ? `${p.name} is speaking` : s.listening ? "Your turn: answer out loud" : s.phase === "running" ? "Thinking" : "";
    avatar?.setStatus(s.listening ? "listening" : "thinking");
    $(root, "#card").dataset.state = s.speaking ? "speaking" : s.listening ? "listening" : "idle";
    $(root, "#time").textContent = clock(s.remaining);
    const left = minutesLeftLabel(s.remaining);   // a screen reader can read the timer; it changes once a minute
    if ($(root, "#time-sr").textContent !== left) $(root, "#time-sr").textContent = left;
    $(root, "#qn").textContent = s.questionIndex >= 0 && s.totalQuestions ? `Question ${s.questionIndex + 1} of ${s.totalQuestions}` : "";
    $(root, "#heard").textContent = s.heard ? `You: ${s.heard}` : s.statusMessage;
    $(root, "#voice-note").textContent = s.voiceNote;
    renderCaption();
    if (s.phase === "finished") { finish(`debrief/${s.sessionId}`); }
    if (s.phase === "failed") {
      closeDevices();
      root.innerHTML = pageShell(ctx, problem("The interview stopped", s.failMessage || "Something went wrong.",
        html`<a class="btn go" href="#/mock/setup">Try again</a> <a class="btn" href="#/home">Back to home</a>`)).value;
    }
  }

  function draw(): void {
    const c = root.querySelector<HTMLCanvasElement>("#wave");
    if (c && !disposed) {
      const g = c.getContext("2d");
      if (g) {
        g.clearRect(0, 0, c.width, c.height);
        const level = ctx.mock.get().speaking ? devs.audio.level() : 0;
        const n = 32;
        g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--green") || "#1E5B4F";
        for (let i = 0; i < n; i++) {
          const wob = reduce ? 0.5 : 0.5 + 0.5 * Math.sin(performance.now() / 120 + i);
          const h = 4 + level * wob * 88;
          g.fillRect(i * 10 + 2, (c.height - h) / 2, 6, h);
        }
      }
      raf = requestAnimationFrame(draw);
    }
  }
  if (!useAvatar) draw();

  const unsub = ctx.mock.subscribe(paint);
  const tick = setInterval(renderCaption, 120);
  paint();

  const camBtn = $<HTMLButtonElement>(root, "#cam-btn");
  const cam = $<HTMLVideoElement>(root, "#cam");
  camBtn.addEventListener("click", async () => {
    $(root, "#cam-err").textContent = "";
    if (devs.camera.on) {
      devs.camera.stop(cam);
      cam.hidden = true;
      camBtn.textContent = "Show my camera";
      camBtn.setAttribute("aria-pressed", "false");
      return;
    }
    try {
      cam.hidden = false;
      await devs.camera.start(cam);
      camBtn.textContent = "Hide my camera";
      camBtn.setAttribute("aria-pressed", "true");
    } catch (e) {
      cam.hidden = true;
      $(root, "#cam-err").textContent = e instanceof MicError ? e.message : "The camera didn't start.";
    }
  });

  async function finish(to: string): Promise<void> {
    closeDevices();
    ctx.go(to);
  }
  $(root, "#end").addEventListener("click", async (e) => {
    const endBtn = e.currentTarget as HTMLButtonElement;   // currentTarget is null again after the await below
    endBtn.disabled = true;
    // Writing the debrief takes a few seconds: say so, rather than leave a disabled button and silence.
    ending = true;
    stateEl.textContent = live.textContent = "Ending the interview and writing your debrief…";
    try {
      await ctx.bridge.request("mock.stop", {}, 60_000);
    } catch (err) {
      ctx.toast((err as Error).message, "error");
      ending = false;
      endBtn.disabled = false;
    }
  });

  return () => {
    disposed = true;
    unsub();
    clearInterval(tick);
    cancelAnimationFrame(raf);
    avatar?.dispose();
    // leaving the page during an interview ends it
    if (ctx.mock.get().phase === "running") void ctx.bridge.request("mock.stop", {}).catch(() => undefined);
    closeDevices();
  };
};
