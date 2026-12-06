import { reactive } from "vue";
import { soundboardApi, type SoundClip, type SoundboardPage } from "../api/soundboard";
import { voicePrefs } from "./voicePrefs";

// Playing a triggered clip.
//
// The audio is a plain <audio> element, not a WebRTC track: voice is a P2P mesh
// with no server in the media path, so a fired clip reaches people as a realtime
// message and each client plays it locally. That also means it never touches the
// call's echo cancellation, which would otherwise have a fair claim that a clip
// coming out of your speakers is echo and duck it.

// Concurrent clips, capped. Two people firing at once should both be heard;
// twenty should not be able to turn a channel into noise no one can talk over.
const MAX_CONCURRENT = 3;
// A stalled download fires neither `ended` nor `error`, and without a clock it
// would hold one of the slots forever — three stalls and the board goes mute
// until reload. Clips are 30s-capped at upload, so this covers any legitimate
// playback with slack.
const MAX_PLAY_MS = 35000;

const playing = new Set<HTMLAudioElement>();

// A clip currently sounding, for the call bar's attribution chip.
export interface NowPlaying {
  key: number;
  room_id: string;
  label: string;
  by: string | null;
}
let nextKey = 1;

export const soundboard = reactive({
  personal: [] as SoundClip[],
  shared: [] as SoundClip[],
  canCurate: false,
  loading: false,
  error: "",
  // Who fired what, shown while it plays. An anonymous airhorn is a moderation
  // problem in a community; the sound always arrives with a name on it.
  nowPlaying: [] as NowPlaying[],
});

export async function loadSoundboard() {
  soundboard.loading = true;
  soundboard.error = "";
  try {
    const res = await soundboardApi.list();
    apply(res.data);
  } catch {
    soundboard.error = "Couldn’t load the soundboard.";
  } finally {
    soundboard.loading = false;
  }
}

function apply(page: SoundboardPage) {
  soundboard.personal = page.personal;
  soundboard.shared = page.shared;
  soundboard.canCurate = page.can_curate;
}

/** Play a clip that somebody fired. Failure is silent on purpose: a sound that
 *  doesn't arrive is a missed joke, and an error toast about it would be more
 *  disruptive than the thing it's reporting. */
export function playClip(clip: {
  url: string | null;
  room_id: string;
  label: string;
  by: string | null;
}) {
  if (!clip.url || playing.size >= MAX_CONCURRENT) return;
  const audio = new Audio(clip.url);
  // Out of the same speaker the call is using. There is no global output volume
  // preference to honour (voicePrefs has per-peer gain and a device), but coming
  // out of the wrong device is the one that would actually confuse someone
  // wearing a headset. Unsupported in some browsers; not worth failing over.
  const sink = voicePrefs.speakerDeviceId;
  if (sink) {
    void (audio as HTMLAudioElement & { setSinkId?: (id: string) => Promise<void> })
      .setSinkId?.(sink)
      .catch(() => undefined);
  }
  playing.add(audio);
  const entry: NowPlaying = {
    key: nextKey++,
    room_id: clip.room_id,
    label: clip.label,
    by: clip.by,
  };
  soundboard.nowPlaying.push(entry);
  const done = () => {
    clearTimeout(deadline);
    playing.delete(audio);
    soundboard.nowPlaying = soundboard.nowPlaying.filter((n) => n.key !== entry.key);
  };
  const deadline = setTimeout(done, MAX_PLAY_MS);
  audio.addEventListener("ended", done);
  audio.addEventListener("error", done);
  void audio.play().catch(done);
}
