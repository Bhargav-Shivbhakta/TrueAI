import type { Ctx } from "../ctx";
import { InterviewerAudio } from "../audio/player";
import { CameraPreview, MicStreamer } from "../audio/mic";

/** The devices of the mock interview that is running. Created by the setup screen (a click, which browsers
 *  require before they play sound) and used by the interview screen. Nothing here records anything. */
export interface MockDevices {
  audio: InterviewerAudio;
  mic: MicStreamer | null;
  camera: CameraPreview;
  off: () => void;
}

let current: MockDevices | null = null;
export const devices = (): MockDevices | null => current;

export function openDevices(ctx: Ctx, mic: MicStreamer | null): MockDevices {
  closeDevices();
  const audio = new InterviewerAudio();
  const camera = new CameraPreview();
  const unsub = ctx.bridge.on("mock.audio", (d) => audio.push(d.pcm_b64, d.sample_rate));
  current = {
    audio, mic, camera,
    off: () => {
      unsub();
      mic?.stop();
      camera.stop();
      audio.close();
    },
  };
  return current;
}

export function closeDevices(): void {
  current?.off();
  current = null;
}
