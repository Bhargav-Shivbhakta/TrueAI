import type { Ctx } from "../ctx";
import { pageShell } from "../components/chrome";
import { hoursLeftLabel, dateLabel } from "../lib/format";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";

/** The buy button before a pass; "Continue" with the hours once there is one (no second purchase offered). */
function buyOrContinue(ctx: Ctx) {
  const u = ctx.hours.get().usage;
  if (u?.has_pass) {
    return html`<a class="btn go" href="#/home" style="min-height:52px;padding:0 26px;font-size:16px">Continue</a>
        <span class="small muted">You have a pass: ${hoursLeftLabel(u.hours_left)}${u.pass_ends ? `, until ${dateLabel(u.pass_ends)}` : ""}.</span>`;
  }
  return html`<a class="btn go" href="#/checkout" style="min-height:52px;padding:0 26px;font-size:16px">Get three weeks for $250</a>
        <span class="small muted">One payment. Nothing renews.<br>Stop early and get back what you didn't use.</span>`;
}

/** Signed out: the buttons ask for an account first, so say so here. */
function accountNote(ctx: Ctx) {
  const a = ctx.auth.get();
  return a.signed_in
    ? html`Signed in as ${a.email}.`
    : html`The pass and the free mock interview need an account: you'll sign in with a code we email you. <a href="#/signin?next=pass" style="font-weight:600">Sign in</a>`;
}

export const pass = (ctx: Ctx): Screen => (root) => {
  root.innerHTML = pageShell(
    ctx,
    html`<div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:64px;align-items:center">
  <section>
    <h1 style="font-size:48px">When your mind goes blank, your own work is right there.</h1>
    <p class="lede">TrueAI listens to the interview and, within about two seconds, puts the right story from your resume and projects beside the call. In your words, with where each point comes from. If something isn't in your profile, it says so.</p>
    <div class="cta-row">
      <div class="cta" id="buy">${buyOrContinue(ctx)}</div>
      <div class="cta"><a class="btn" href="#/mock/setup?free=1" style="min-height:52px;padding:0 26px;font-size:16px">Try a free ${ctx.hello.free_minutes}-minute mock interview</a>
        <span class="small muted">No card needed.<br>You get a debrief at the end.</span></div>
    </div>
    <p class="small muted" id="acct-note" style="margin:18px 0 0">${accountNote(ctx)}</p>
  </section>
  <figure class="demo" style="margin:0" aria-label="Example: the live panel answering an interview question">
    <div class="bar2"><span><span class="dot" aria-hidden="true"></span>TrueAI, beside your Zoom call</span>
      <span class="stamp"><span class="listening" aria-hidden="true">Listening</span><span class="answered ok">Answer ready in 0.9 s</span></span></div>
    <p class="q">“How did you keep the cache consistent when the database changed?”</p>
    <div style="display:flex;flex-direction:column;gap:12px;--mw:100px">
      <div class="m pt p1"><div class="src">Cache Service</div><div class="txt serif" style="font-size:17px">I wrote through on every update, so the cache and the database changed together.</div></div>
      <div class="m pt p2"><div class="src">Cache Service</div><div class="txt serif" style="font-size:17px">Changes outside the API came through a change feed that cleared the affected keys.</div></div>
      <div class="m pt p3"><div class="src">General knowledge</div><div class="txt serif" style="font-size:17px">Write-through costs a little write latency, in exchange for never serving stale reads.</div></div>
    </div>
    <div class="flag pt p4" style="margin-top:16px"><strong>Not in your profile:</strong> requests per second. Say instead: <span class="serif" style="font-size:16px">“I didn't measure peak traffic, but I'd load-test it and watch p95.”</span></div>
  </figure>
</div>
<div class="proof">
  <div><h2>Knows your whole field</h2><span class="muted small">Technical and "how would you" questions get a full, worked answer, marked as general knowledge.</span></div>
  <div><h2>Only claims what you did</h2><span class="muted small">Anything about your past comes from your resume or projects, with its source. If it isn't there, TrueAI says so instead of guessing.</span></div>
  <div><h2>Practice is included</h2><span class="muted small">Mock interviews are included and count toward your 50 hours. A debrief after every session, live or mock.</span></div>
</div>
<p class="small muted" style="margin:22px 0 0">Your resume, projects and transcripts are kept on your computer, never on TrueAI's servers. Ask the interviewer before each live session; TrueAI stays visible on your screen.</p>`,
    { step: { n: 1, label: "your pass", pct: 20 } },
  ).value;
  // The hours may arrive after the first paint: keep the button right without re-rendering the page.
  const refresh = () => {
    const el = root.querySelector("#buy");
    const next = buyOrContinue(ctx).value;
    if (el && el.innerHTML !== next) $(root, "#buy").innerHTML = next;
    const note = root.querySelector("#acct-note");
    if (note && note.innerHTML !== accountNote(ctx).value) note.innerHTML = accountNote(ctx).value;
  };
  const stops = [ctx.hours.subscribe(refresh), ctx.auth.subscribe(refresh)];
  return () => stops.forEach((stop) => stop());
};
