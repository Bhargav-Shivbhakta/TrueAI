// The 3D interviewer. @interviewflowai/talking-avatar (MIT) with its built-in Microsoft Rocketbox (MIT) avatars,
// the lip-sync model and both avatar files served from this app (public/avatars). Nothing comes from a CDN: the
// package's default CDN addresses are never used because both urls are passed in.

export interface AvatarHandle {
  attach(stream: MediaStream): Promise<void>;
  setStatus(status: "listening" | "thinking"): void;
  dispose(): void;
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

const url = (name: string): string => new URL(`avatars/${name}`, document.baseURI).href;

/** Returns null when the avatar can't be shown (no WebGL, or it failed to load): the caller shows the static card. */
export async function createAvatar(container: HTMLElement, kind: "female" | "male"): Promise<AvatarHandle | null> {
  if (!webglAvailable()) return null;
  try {
    const { TalkingAvatar } = await import("@interviewflowai/talking-avatar");
    const avatar = new TalkingAvatar({
      container,
      avatarUrl: url(`${kind}.glb`),
      modelUrl: url("viseme-model.bin"),
      onError: (e: Error) => console.warn("avatar:", e.message),
    });
    await avatar.ready;
    return {
      attach: (stream) => avatar.attachStream(stream),
      setStatus: (s) => avatar.setStatus(s),
      dispose: () => avatar.dispose(),
    };
  } catch (e) {
    console.warn("avatar unavailable:", (e as Error).message);
    return null;
  }
}
