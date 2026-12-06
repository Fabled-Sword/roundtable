<template>
  <router-link
    :to="`/rooms/${room.id}`"
    class="relative block w-full text-left py-1.5 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    :class="[active ? 'bg-slate' : 'hover:bg-slate', isSilenced(room) ? 'opacity-60' : '', padding]"
    :aria-current="active ? 'page' : undefined"
    @click="emit('navigate')"
    @contextmenu.prevent="emit('menu', $event)"
  >
    <!-- Something happened here. A bar rather than a number, because nobody
         decides anything differently between 10 unread and 41 — and because a
         number is now reserved for the rarer thing below. Sits on the rail's
         edge, outside the row's own rounded rect, so a column of them reads as
         one list of marks rather than as decoration inside each row. -->
    <span
      v-if="unread"
      class="absolute -left-1 top-1/2 -translate-y-1/2 w-[3px] h-[18px] rounded-full bg-parchment"
      aria-hidden="true"
    ></span>
    <span class="flex items-center justify-between gap-2">
      <span class="text-sm truncate flex items-center gap-1.5 min-w-0" :class="nameClass">
        <!-- ONE leading slot, always 24px wide, so every name in the rail starts
             at the same x whatever is in it. A FACE means a person; a Hash means
             a place you can talk in, and a channel wearing a letter for a face
             was a small lie about what it is.
             There is no third case. A `dm` room always holds exactly two people
             — the create path adds two members and nothing can add a third — so
             a conversation with several people is a NAMED standing room, which
             is a place. -->
        <UserAvatar
          v-if="isPerson"
          :name="title"
          :avatar-path="otherAvatar"
          box="w-6 h-6"
          text="text-[10px]"
        />
        <!-- A channel inside a space is drawn as its CHILD: a smaller hash,
             pushed in so it starts where the space's name does. The space's own
             tile is the bigger mark above it, so no child is drawn larger than
             its parent. -->
        <span
          v-else
          class="shrink-0 grid place-items-center"
          :class="[hashClass, nested ? 'w-4' : 'w-6']"
        >
          <Hash :size="nested ? 12 : 14" />
        </span>
        <Pin v-if="room.pinned" :size="12" class="text-accent fill-accent shrink-0" />
        <span class="truncate">{{ title }}</span>
      </span>
      <span class="flex items-center gap-1 shrink-0">
        <!-- Somebody is talking in there RIGHT NOW. Not part of the unread
             ranking below and deliberately outside its either/or: those marks
             say what you have missed, this one says what is happening, and a
             call you can still walk into is the one thing on this rail that
             stops being true if you wait.

             Moss, the app's "live" colour, and never the accent pill's shape —
             a filled pill already means "somebody addressed you", and voice is
             addressed to nobody in particular. It survives silencing too: a
             muted room is one you asked not to be interrupted by, not one you
             asked to be lied to about. -->
        <span
          v-if="inVoice.length"
          class="flex items-center gap-0.5 text-moss"
          :aria-label="voiceLabel"
          :title="voiceNames || voiceLabel"
        >
          <Headphones :size="12" />
          <span class="text-[10px] tabular-nums">{{ inVoice.length }}</span>
        </span>
        <BellOff v-if="isSilenced(room)" :size="12" class="text-ash" />
        <!-- The accent, not the error red. Red in this app already means Leave,
             failed send, destructive — a red pill on a channel would read as
             "something is wrong in here" rather than "someone is talking to
             you". -->
        <span
          v-else-if="mentions > 0"
          class="bg-accent text-oncolor text-[10px] rounded-full px-1.5 py-0.5 tabular-nums"
          :aria-label="`${mentions} ${mentions === 1 ? 'message' : 'messages'} for you`"
        >
          {{ mentions > 99 ? "99+" : mentions }}
        </span>
      </span>
    </span>
    <!-- Preview lines belong to PEOPLE. What somebody last said to you is
         usually the whole reason you look; the last line of a forty-message
         channel is a fragment out of context, and every channel carrying one is
         most of why this rail was so tall. The caller passes "" for a place. -->
    <span v-if="preview" class="block text-xs truncate pl-[1.875rem]" :class="previewClass">
      {{ preview }}
    </span>
  </router-link>
</template>

<script setup lang="ts">
// One conversation in the rail. Extracted when spaces became collapsible
// sections: the same row now appears under Conversations and under each space,
// and two copies of it would drift the moment either grew a control.
//
// The space's NAME is deliberately not here: the row sits under the space's
// own heading, so it would be the heading repeated on every line.
//
// The row carries THREE marks, ranked, rather than one number for
// everything:
//
//   weight  nothing new here → the row recedes; anything new → it stays bright
//   pip     something happened
//   count   somebody addressed you, and only then
//
// Most of the signal is the weight, which costs no space at all. The rail used
// to render every room identically and let one green number carry the whole
// job, so a busy channel shouted louder than the one where you were named.
import { computed } from "vue";
import { BellOff, Hash, Headphones, Pin } from "lucide-vue-next";
import type { ChatRoom } from "../api/chat";
import { isSilenced } from "../utils/notifyLevel";
import UserAvatar from "./UserAvatar.vue";
import { useSessionStore } from "../stores/session";
import { callParticipants } from "../stores/voiceCall";

const props = defineProps<{
  room: ChatRoom;
  active: boolean;
  title: string;
  // Empty for a place — see the template. Not optional, so a new caller has to
  // decide rather than inherit a default.
  preview: string;
  /** A channel inside a space, drawn under that space's heading. Only these
   *  indent: everything else has no parent on screen to indent beneath. */
  nested?: boolean;
}>();

const isPerson = computed(() => props.room.kind === "dm");

/**
 * The row's horizontal padding, swapped whole rather than layered.
 *
 * Two padding-left utilities on one element are decided by stylesheet order,
 * not by the order they are written in — so a nested row gets ONE class that
 * sets both sides. `pl-14` lands the glyph exactly where a space's name begins,
 * which is what makes the run of rows read as belonging to the heading above.
 */
const padding = computed(() => (props.nested ? "pl-14 pr-2" : "px-2"));

// The other person's picture. A DM is always exactly two people, so there is
// never a question of which member's face stands for the room.
const session = useSessionStore();
const otherAvatar = computed(
  () => props.room.members.find((m) => m.id !== session.user?.id)?.avatar_path ?? null,
);

const emit = defineEmits<{ navigate: []; menu: [MouseEvent] }>();

// The room you are reading is not a room with news in it, whatever the count
// said when the list was last fetched.
const unread = computed(
  () => props.room.unread_count > 0 && !props.active && !isSilenced(props.room),
);

// A DM is addressed to you by definition, so counting would badge every DM
// forever — and a mark that is always on is not a mark. The row already carries
// a person's name, which says "this is for you" better than a number can.
const mentions = computed(() =>
  props.room.kind === "dm" || props.active ? 0 : props.room.mention_count,
);

/**
 * Who is in this room's call, if anyone.
 *
 * Free: the server already pushes a `voice-presence` roster to every member of
 * a room whether or not they are in the call, and the store already asks for a
 * snapshot of every room's roster when the socket comes up. Voice has been
 * built for months and the rail was the last place that could not say so.
 *
 * No check on `voice_enabled` — an instance with voice off has nobody in a
 * call, so the roster is the truth and a second opinion could only disagree
 * with it.
 */
const inVoice = computed(() => callParticipants(props.room.id));
const voiceLabel = computed(() =>
  inVoice.value.length === 1 ? "1 person in voice" : `${inVoice.value.length} people in voice`,
);
// Names on hover, because "3" answers how many and never who — and who is the
// half that decides whether you join.
const voiceNames = computed(() =>
  inVoice.value.map((p) => p.name).filter(Boolean).join(", "),
);

// Deliberately expressed as CONTRAST rather than as brightness: this reads
// correctly in the light theme too, where a quiet room recedes by going lighter
// rather than darker. Naming the tokens the other way round would have made the
// light theme show unread rooms as the faint ones.
const nameClass = computed(() =>
  unread.value ? "text-parchment font-semibold" : "text-vellum",
);
const hashClass = computed(() => (unread.value ? "text-vellum" : "text-ash"));
const previewClass = computed(() => (unread.value ? "text-vellum" : "text-ash"));
</script>
