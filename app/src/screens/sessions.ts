import type { Ctx } from "../ctx";
import { appShell, empty, loading, problem } from "../components/chrome";
import { html } from "../lib/html";
import type { Screen } from "../lib/router";

export const sessions = (ctx: Ctx): Screen => async (root) => {
  root.innerHTML = appShell(ctx, "sessions", loading("Loading your sessions")).value;
  try {
    const { sessions: list } = await ctx.bridge.request<{ sessions: { id: string; title: string; label: string }[] }>("sessions.list");
    const body = list.length
      ? html`<h1>Past sessions</h1><p class="lede">Debriefs and transcripts, saved on this computer only.</p>
        <div style="margin-top:28px;max-width:720px">${list.map((r, i) => html`<a class="row" href="#/debrief/${r.id}" style="text-decoration:none;${i === list.length - 1 ? "border-bottom:1px solid var(--rule)" : ""}"><span><span style="font-weight:600">${r.title}</span><br><span class="small muted">${r.label}</span></span><span class="small" style="font-weight:600;text-decoration:underline">Debrief</span></a>`)}</div>`
      : html`<h1>Past sessions</h1>${empty("Nothing here yet", "After a live session or a mock interview, its debrief shows up here.", html`<a class="btn go" href="#/mock/setup">Run a mock interview</a>`)}`;
    root.innerHTML = appShell(ctx, "sessions", body).value;
  } catch (e) {
    root.innerHTML = appShell(ctx, "sessions", problem("We couldn't load your sessions", (e as Error).message)).value;
  }
};
