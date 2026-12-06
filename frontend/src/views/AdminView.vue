<template>
  <div class="page-container space-y-5">
    <h1 class="font-display text-2xl text-parchment">Admin</h1>

    <!-- Scrolls sideways rather than wrapping. Fourteen tabs do not fit a phone,
         and the two ways out are not equal: wrapping puts three rows of chrome
         above every screen AND breaks the underline, since only the last row
         would meet the container's border. A single scrolling row keeps the
         active tab's underline meaning what it means.
         `shrink-0` is the other half — without it flex squeezes the labels
         instead of overflowing, and the tabs stop fitting their labels. -->
    <div class="flex gap-2 border-b border-pewter overflow-x-auto">
      <button
        v-for="t in visibleTabs"
        :key="t"
        type="button"
        class="shrink-0 px-3 py-2 text-sm -mb-px border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-t"
        :class="tab === t ? 'border-accent text-parchment' : 'border-transparent text-vellum hover:text-parchment'"
        @click="tab = t"
      >
        {{ TAB_LABELS[t] }}
      </button>
    </div>

    <p v-if="error" class="text-error text-sm" role="alert">{{ error }}</p>

    <AdminInsights v-if="tab === 'insights'" />

    <!-- ───────────────────────────── Users ───────────────────────────── -->
    <section v-else-if="tab === 'users'" class="space-y-3">
      <BaseInput v-model="userQuery" type="search" placeholder="Search by name or email…" aria-label="Search users" />

      <p v-if="loadingUsers && users.length === 0" class="text-ash text-sm">Loading users…</p>
      <p v-else-if="!loadingUsers && users.length === 0" class="text-ash text-sm">No users match.</p>

      <ul class="space-y-1">
        <li
          v-for="u in users"
          :key="u.id"
          class="flex items-center gap-3 px-3 py-2 rounded-md border border-pewter bg-iron"
        >
          <div class="min-w-0 flex-1">
            <div class="text-sm text-parchment truncate">
              {{ u.display_name }}
              <span v-if="u.is_admin" class="ml-1 text-[10px] uppercase tracking-wide text-accent">admin</span>
              <span v-if="u.suspended_at" class="ml-1 text-[10px] uppercase tracking-wide text-error">suspended</span>
              <span v-if="u.id === selfId" class="ml-1 text-[10px] text-ash">you</span>
            </div>
            <div class="text-ash text-xs truncate">@{{ u.handle }} · {{ u.email }}</div>
            <div v-if="u.suspended_at" class="text-error/80 text-[11px] truncate">
              {{ u.suspension_reason || "No reason given" }}
              <span v-if="u.suspended_until"> · until {{ fmtDate(u.suspended_until) }}</span>
              <span v-else> · indefinite</span>
              <!-- Said in the LIST, where somebody scanning for the odd one out
                   is actually looking. A suspension answering no report is
                   allowed; it is supposed to stand out. -->
              <span v-if="!u.suspension_report_id" class="text-ash"> · no report cited</span>
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              v-if="!u.suspended_at"
              type="button"
              class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 disabled:opacity-40 disabled:cursor-not-allowed"
              :disabled="u.id === selfId || u.is_admin || busy === u.id"
              :title="u.is_admin ? 'Demote before suspending' : 'Suspend this user'"
              @click="suspendTarget = { id: u.id, name: u.display_name }"
            >
              Suspend
            </button>
            <button
              v-else
              type="button"
              class="text-xs text-vellum hover:text-moss focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 disabled:opacity-40"
              :disabled="busy === u.id"
              @click="act(u, () => adminApi.unsuspend(u.id))"
            >
              Unsuspend
            </button>
            <button
              v-if="!u.is_admin"
              type="button"
              class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 disabled:opacity-40"
              :disabled="busy === u.id"
              @click="act(u, () => adminApi.promote(u.id))"
            >
              Make admin
            </button>
            <button
              v-else
              type="button"
              class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 disabled:opacity-40 disabled:cursor-not-allowed"
              :disabled="u.id === selfId || busy === u.id"
              :title="u.id === selfId ? 'You cannot remove your own admin' : 'Remove admin'"
              @click="act(u, () => adminApi.demote(u.id))"
            >
              Remove admin
            </button>
          </div>
        </li>
      </ul>
    </section>

    <!-- ──────────────────────────── Settings ─────────────────────────── -->
    <section v-else-if="tab === 'settings'" class="space-y-5">
      <!-- Storage first: it is the only thing on this page that can take the
           instance down, and it does it without warning. Nothing reaps images,
           so this only ever grows — and because files are served by path out of
           dated subdirectories, nothing gets gradually slower as it does. It is
           fine until the disk is full and Postgres cannot write. -->
      <!-- Recurring work that has stopped or is failing. Above the dead-job
           list because it is the worse finding of the two: a dead job means one
           piece of work did not happen, whereas a stalled sweep means a whole
           category stopped happening and will not resume on its own.
           Same empty-when-fine rule as below. -->
      <div v-if="sweepsError || sweepProblems.length" class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Scheduled work</h2>
        <p class="text-ash text-xs">
          Work that runs on a schedule — the nightly cleanup, the digest email, the
          engagement recompute. These are listed only when one is failing or has gone
          quiet; a sweep that stops running raises no error anywhere, so this is the
          only place it shows.
        </p>
        <div v-if="sweepsError" class="text-error text-xs">{{ sweepsError }}</div>
        <div v-else class="rounded-md border border-pewter bg-iron divide-y divide-pewter">
          <div v-for="sweep in sweepProblems" :key="sweep.name" class="p-3 space-y-1">
            <div class="flex items-baseline justify-between gap-3">
              <span class="text-parchment text-xs font-medium">{{ sweep.label }}</span>
              <!-- Overdue outranks failed in the label: a sweep that has not run
                   cannot have a current error, and "last failed three weeks ago"
                   would read as stale news rather than an ongoing outage. -->
              <span class="text-error text-[11px] shrink-0">
                {{ sweep.overdue ? "not running" : "failing" }}
              </span>
            </div>
            <p class="text-ash text-[11px]">
              <template v-if="sweep.last_run_at">
                Last ran {{ relativeTime(sweep.last_run_at) }}<template v-if="sweep.last_ok_at">,
                last succeeded {{ relativeTime(sweep.last_ok_at) }}</template
                ><template v-else>, and has never succeeded</template>.
              </template>
              <template v-else>Has never run.</template>
            </p>
            <p
              v-if="sweep.last_error"
              class="text-vellum text-[11px] font-mono overflow-x-auto whitespace-pre"
            >{{ sweep.last_error }}</p>
          </div>
        </div>
      </div>

      <!-- Only rendered when something has actually failed. An empty background
           queue is the normal state, and an empty-state card for it would train
           an operator to scroll past the one place a real failure appears. -->
      <div v-if="deadJobsError || deadJobs.length" class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Background work</h2>
        <p class="text-ash text-xs">
          Jobs that ran out of retries and stopped. The work did not happen — a link never
          got its preview, a picture never finished processing — and it will not be retried
          on its own.
        </p>
        <div v-if="deadJobsError" class="text-error text-xs">{{ deadJobsError }}</div>
        <div v-else class="rounded-md border border-pewter bg-iron divide-y divide-pewter">
          <div v-for="job in deadJobs" :key="job.id" class="p-3 space-y-1">
            <div class="flex items-baseline justify-between gap-3">
              <span class="text-parchment text-xs font-medium">
                {{ job.kind }} · {{ job.target_type }}
              </span>
              <span class="text-ash text-[11px] tabular-nums shrink-0">
                {{ job.died_at ? relativeTime(job.died_at) : "" }} · {{ job.attempts }} attempts
              </span>
            </div>
            <!-- The error is the whole reason the row was kept, so it is shown in
                 full rather than truncated to fit. It can scroll; the page cannot. -->
            <p
              v-if="job.last_error"
              class="text-vellum text-[11px] font-mono overflow-x-auto whitespace-pre"
            >{{ job.last_error }}</p>
            <p class="text-ash text-[11px] font-mono">{{ job.target_id }}</p>
          </div>
          <p v-if="deadJobTotal > deadJobs.length" class="p-3 text-ash text-xs">
            Showing {{ deadJobs.length }} of {{ deadJobTotal.toLocaleString() }}.
          </p>
        </div>
      </div>

      <div class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Storage</h2>
        <p class="text-ash text-xs">
          What member uploads are using on this server. Images are never removed automatically,
          so this only grows.
        </p>
        <div v-if="storageError" class="text-error text-xs">{{ storageError }}</div>
        <div v-else-if="!storage" class="text-ash text-xs">Measuring…</div>
        <div v-else class="rounded-md border border-pewter bg-iron p-3 space-y-3">
          <div class="flex items-baseline justify-between gap-3">
            <span class="text-parchment text-lg tabular-nums">{{ formatBytes(storage.total_bytes) }}</span>
            <span class="text-ash text-xs tabular-nums">
              {{ storage.total_files.toLocaleString() }} files
            </span>
          </div>
          <!-- Free space is the number that actually matters. "4.2 GB of media"
               says nothing on its own; how close the cliff is depends on the
               filesystem the media root sits on, not on us. -->
          <div v-if="storage.disk" class="space-y-1">
            <div class="h-1.5 rounded-full bg-slate overflow-hidden">
              <div
                class="h-full rounded-full"
                :class="diskWarning ? 'bg-warning' : 'bg-accent'"
                :style="{ width: `${Math.min(100, diskUsedFraction * 100).toFixed(1)}%` }"
              ></div>
            </div>
            <p class="text-ash text-xs tabular-nums">
              {{ formatBytes(storage.disk.free_bytes) }} free of
              {{ formatBytes(storage.disk.total_bytes) }} on this disk
              <span class="text-vellum">({{ diskUsedPercent }}% used)</span>
            </p>
            <!-- The whole point of the threshold: past it the card stops
                 reporting and says something. The percentage is already on the
                 line above, so this spends its words on what an operator can
                 actually DO — the three levers, in the order they cost. -->
            <p v-if="diskWarning" class="text-warning text-xs">
              Past your {{ settings?.storage_warn_percent ?? DEFAULT_WARN_PERCENT }}% mark. This disk is
              shared with everything else on the box, including the database — when it
              fills, writes stop. Nothing below reclaims space except the sweep, and only
              for files nothing points at.
            </p>
          </div>
          <dl class="space-y-1">
            <div v-for="row in storage.by_kind" :key="row.kind" class="flex justify-between gap-3 text-xs">
              <dt class="text-ash capitalize">{{ row.kind }} ({{ row.assets.toLocaleString() }})</dt>
              <dd class="text-vellum tabular-nums">{{ formatBytes(row.bytes) }}</dd>
            </div>
            <!-- Only worth a line when there is something to explain. Bytes no
                 asset claims are a different leak from rows nothing references,
                 and no amount of tidying inside the app reclaims them. -->
            <div v-if="storage.untracked_bytes > 0" class="flex justify-between gap-3 text-xs">
              <dt class="text-ash">
                Unaccounted ({{ storage.untracked_files.toLocaleString() }})
              </dt>
              <dd class="text-vellum tabular-nums">{{ formatBytes(storage.untracked_bytes) }}</dd>
            </div>
          </dl>
          <p class="text-ash text-[11px]">
            Measured {{ storageMeasuredAt }} · {{ storage.media_root }}
          </p>
        </div>
        <!-- Directly under the number it acts on: "Unaccounted" is the line
             this control is about, and putting the knob anywhere else would
             make an operator carry a figure across the page to use it.
             Deliberately a SIBLING of the card rather than inside it, so the
             sweep can still be turned off on an instance where the measurement
             itself is failing. -->
        <div class="rounded-md border border-pewter bg-iron p-3 space-y-3">
          <div>
            <label class="flex items-center gap-2 text-sm text-parchment">
              Warn when this disk is over
              <input
                type="number"
                min="0"
                max="99"
                class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                :value="settings?.storage_warn_percent ?? DEFAULT_WARN_PERCENT"
                @change="setStorageWarnPercent(($event.target as HTMLInputElement).value)"
              />
              % full
            </label>
            <p class="text-ash text-xs mt-1">
              The bar above turns amber and says so. The right number depends on the box
              rather than on us — 80% of a large disk is still room to breathe, 80% of a
              small one is not much. <strong class="text-vellum">0 never warns.</strong>
            </p>
          </div>
          <div>
            <label class="flex items-center gap-2 text-sm text-parchment">
              Delete unaccounted files after
              <input
                type="number"
                min="0"
                max="365"
                class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                :value="settings?.media_orphan_days ?? 7"
                @change="setMediaOrphanDays(($event.target as HTMLInputElement).value)"
              />
              days
            </label>
            <p class="text-ash text-xs mt-1">
              A nightly sweep removes files no picture, avatar, emoji or link preview points
              at — what the Unaccounted line above counts. Only files nothing claims; a photo
              in somebody's gallery is never touched, even if the message it was sent in is
              gone. <strong class="text-vellum">0 never deletes anything.</strong>
            </p>
            <p class="text-ash text-xs mt-1">
              The delay is not politeness. A rendition is written to disk a moment before the
              record that claims it, so a file minutes old may simply be an upload in progress.
            </p>
          </div>
        </div>
      </div>

      <!-- Directly under Storage, because this is the lever an operator reaches
           for having just looked at the gauge. Animation is the one upload kind
           whose cost is set by a policy rather than by what somebody sent, so it
           is the one number on this page that can actually move the figure
           above. -->
      <div class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Animated pictures</h2>
        <p class="text-ash text-xs">
          GIFs and animated WebP are re-encoded before they are served, bounded by these
          two numbers. Nobody knows the right answer for an instance until real animations
          have gone through it, so they are here rather than compiled in.
        </p>
        <div class="rounded-md border border-pewter bg-iron p-3 space-y-3">
          <div>
            <label class="flex items-center gap-2 text-sm text-parchment">
              Serve animation at most
              <input
                type="number"
                min="64"
                max="1920"
                step="16"
                class="w-24 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                :value="settings?.animated_max_width ?? 480"
                @change="setAnimatedMaxWidth(($event.target as HTMLInputElement).value)"
              />
              pixels wide
            </label>
            <p class="text-ash text-xs mt-1">
              Motion hides detail, so width is the cheapest thing to give up — it cuts both
              the download and the work a phone does decoding every frame. Nothing is ever
              enlarged, so a narrower source keeps its own width.
            </p>
          </div>
          <div>
            <label class="flex items-center gap-2 text-sm text-parchment">
              Total budget
              <input
                type="number"
                min="1"
                max="2000"
                class="w-24 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                :value="settings?.animated_budget_mp ?? 40"
                @change="setAnimatedBudget(($event.target as HTMLInputElement).value)"
              />
              megapixels
            </label>
            <p class="text-ash text-xs mt-1">
              Every frame, added up: frames × width × height. A frame count on its own
              would mean nothing without a size attached to it.
            </p>
          </div>
          <div>
            <label class="flex items-center gap-2 text-sm text-parchment">
              Give up after
              <input
                type="number"
                min="5"
                max="600"
                class="w-24 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                :value="settings?.animated_timeout_seconds ?? 60"
                @change="setAnimatedTimeout(($event.target as HTMLInputElement).value)"
              />
              seconds
            </label>
            <p class="text-ash text-xs mt-1">
              The two numbers above bound what gets served; this one bounds the work. A
              small file can decode to enormous frames, and until a conversion has started
              there is no way to tell — so one is converted at a time, in a process that
              can be killed, and this is when. An upload that hits this is reported to
              whoever posted it as a failure, with the reason.
            </p>
          </div>
          <!-- The two ceilings above are abstract on their own. This is what they
               come to, in the units somebody actually pictures. -->
          <p class="text-vellum text-xs">
            At these settings a widescreen animation is served at
            <span class="tabular-nums">{{ animatedCeiling.width }}×{{ animatedCeiling.height }}</span>
            and may run about
            <span class="tabular-nums">{{ animatedCeiling.frames.toLocaleString() }}</span> frames —
            roughly <span class="tabular-nums">{{ animatedCeiling.seconds }}</span> seconds at 20 fps.
            Longer ones drop frames evenly to fit, keeping their full length. Anything that
            would fall below 5 fps doing so is refused, because a slideshow is not an
            animation — and a refused upload is a failed upload, reported to whoever
            posted it rather than quietly landing as a photograph.
          </p>
          <p class="text-ash text-[11px]">
            Applies to what is uploaded next — and to anything refused in the last week,
            which keeps its original that long. Raising a limit here is what makes the
            member's "Try again" work, which is why the refusal tells them to ask you.
          </p>
        </div>
      </div>

      <!-- The one part of the welcome disclosure an operator writes. Everything
           below it on that page describes what the code does, so it is not
           editable — a settings row holding a privacy claim is a claim that can
           drift away from the code that was supposed to be making it true. -->
      <div class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Welcome note</h2>
        <p class="text-ash text-xs">
          Shown once to every member, above the page explaining what this software does
          with what they post and what it does not protect them from. Your words go at
          the top; the explanation itself is fixed, because it has to stay true to the
          code. Leave blank to show the explanation alone.
        </p>
        <div class="rounded-md border border-pewter bg-iron p-3 space-y-2">
          <textarea
            rows="4"
            class="w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            placeholder="Welcome. This is a small community for…"
            :value="settings?.welcome_intro ?? ''"
            @change="setWelcomeIntro(($event.target as HTMLTextAreaElement).value)"
          ></textarea>
          <p class="text-ash text-xs">
            Members can re-read the page any time from their own Settings. Changing this
            note does not show it to anybody again — that only happens when what the
            software actually does changes.
          </p>
        </div>
      </div>

      <div class="space-y-2">
        <h2 class="text-parchment text-sm font-medium">Registration</h2>
        <p class="text-ash text-xs">Controls who can create an account on this instance.</p>
        <div class="space-y-1">
          <label
            v-for="opt in regModes"
            :key="opt.value"
            class="flex items-start gap-2 px-3 py-2 rounded-md border cursor-pointer"
            :class="settings?.registration_mode === opt.value ? 'border-accent bg-slate/40' : 'border-pewter bg-iron'"
          >
            <input
              type="radio"
              class="mt-1 accent-accent"
              :value="opt.value"
              :checked="settings?.registration_mode === opt.value"
              @change="setMode(opt.value)"
            />
            <span>
              <span class="block text-sm text-parchment">{{ opt.label }}</span>
              <span class="block text-ash text-xs">{{ opt.help }}</span>
            </span>
          </label>
        </div>
        <!-- Without SMTP, native.py lets every sign-up in unconfirmed (and heals
             unconfirmed accounts at login), so say so where the owner decides
             who may register, not only down in the SMTP card. -->
        <p v-if="settings && !settings.smtp_host && settings.registration_mode !== 'closed'" class="text-warning text-xs">
          Email isn't set up, so new accounts don't have to confirm an email address. Nothing stops
          one person opening several accounts{{
            settings.registration_mode === "invite" ? " with the invites they're given" : ""
          }}. Set up Email (SMTP) below to require every new account to confirm a real inbox. That
          is the most basic protection; it slows duplicate accounts, it doesn't prevent them.
        </p>
      </div>

      <label class="flex items-center gap-2 text-sm text-parchment">
        <input
          type="checkbox"
          class="accent-accent"
          :checked="settings?.members_can_invite === true"
          @change="setMembersCanInvite(($event.target as HTMLInputElement).checked)"
        />
        Let members (not just admins) create invites
      </label>

      <div>
        <p class="text-sm text-parchment mb-1">Member-created groups</p>
        <p class="text-ash text-xs mb-2">
          Review exists mainly to stop the community splitting across several
          spaces for the same thing — a reviewer sees each proposal beside the
          groups it resembles.
        </p>
        <div class="space-y-1.5">
          <label
            v-for="opt in GROUP_CREATION_OPTIONS"
            :key="opt.value"
            class="flex items-start gap-2 text-sm text-parchment"
          >
            <input
              type="radio"
              class="mt-1 accent-accent"
              :value="opt.value"
              :checked="settings?.group_creation === opt.value"
              @change="setGroupCreation(opt.value)"
            />
            <span>
              <span class="block text-sm text-parchment">{{ opt.label }}</span>
              <span class="block text-ash text-xs">{{ opt.help }}</span>
            </span>
          </label>
        </div>

        <label class="flex items-center gap-2 text-sm text-parchment mt-3">
          Most channels per space
          <input
            type="number"
            min="1"
            max="50"
            class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :value="settings?.group_max_channels ?? 10"
            @change="setGroupMaxChannels(($event.target as HTMLInputElement).value)"
          />
        </label>
        <p class="text-ash text-xs mt-1">
          A space with fifty channels is one nobody finds anything in, and the
          sidebar is shared with every other space a person belongs to.
        </p>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          Keep read notifications for
          <input
            type="number"
            min="0"
            max="3650"
            class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :value="settings?.notification_retention_days ?? 90"
            @change="setNotificationRetention(($event.target as HTMLInputElement).value)"
          />
          days
        </label>
        <p class="text-ash text-xs mt-1">
          A nightly sweep deletes read notifications older than this; unread ones
          are always kept. 0 keeps everything forever.
        </p>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          Largest attachment
          <input
            type="number"
            min="1"
            max="1024"
            class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :value="settings?.attachment_max_mb ?? 25"
            @change="setAttachmentMaxMb(($event.target as HTMLInputElement).value)"
          />
          MB
        </label>
        <p class="text-ash text-xs mt-1">
          Per file. Can't exceed the upload limit the server process itself
          accepts — raising it past that needs ROUNDTABLE_MAX_UPLOAD_BYTES
          raised first, or uploads die before this rule is ever consulted.
        </p>
      </div>

      <div>
        <label class="block text-sm text-parchment">
          File types members may attach
          <input
            type="text"
            class="mt-1 w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            placeholder="pdf, zip, txt, …"
            :value="settings?.attachment_extensions ?? ''"
            @change="setAttachmentExtensions(($event.target as HTMLInputElement).value)"
          />
        </label>
        <p class="text-ash text-xs mt-1">
          Comma-separated. Leave blank for the shipped list (documents, archives
          and plain text). This is about what belongs in your community, not
          safety: attachments are always served as downloads with a type we
          choose, never rendered, and anything runnable — .exe, .sh, .apk and
          the rest — is refused whatever you put here.
        </p>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          Trusted reverse-proxy hops
          <input
            type="number"
            min="0"
            max="5"
            class="w-20 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :value="settings?.trusted_proxy_hops ?? 1"
            @change="setTrustedProxyHops(($event.target as HTMLInputElement).value)"
          />
        </label>
        <p class="text-ash text-xs mt-1">
          How many proxies you run between visitors and this app — used to read
          each visitor’s real address for things like sign-up rate limits. 1 is
          the usual TLS reverse proxy in front (see docs/reverse-proxy.md); use
          2 if a proxying CDN like Cloudflare sits in front of that. Too high
          lets visitors fake their address; too low blames your proxy for
          everyone’s traffic.
        </p>
      </div>

      <!-- The two headers that can lock people out when set wrong
           (security/headers.py). Both off until turned on here. -->
      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          <input
            type="checkbox"
            class="accent-accent"
            :checked="settings?.csp_enforce === true"
            @change="setSecurityHeader({ csp_enforce: ($event.target as HTMLInputElement).checked })"
          />
          Enforce the content policy
        </label>
        <p class="text-ash text-xs mt-1 ml-6">
          Browsers refuse scripts, frames and connections this app doesn’t load itself. Until
          this is on they only report what they would refuse, as “content policy” warnings in
          Logs. Turn it on once those have stopped appearing; if a page breaks afterwards,
          turn it off and check Logs.
        </p>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          <input
            type="checkbox"
            class="accent-accent"
            :checked="settings?.hsts_enabled === true"
            @change="setSecurityHeader({ hsts_enabled: ($event.target as HTMLInputElement).checked })"
          />
          Tell browsers to use HTTPS only (HSTS)
        </label>
        <p class="text-ash text-xs mt-1 ml-6">
          Sent only when your proxy reports the visit came over HTTPS. Browsers then refuse plain
          HTTP to this address for a year, and turning this off does not undo that for anyone who
          has already visited. Only turn it on if this address will always have HTTPS.
        </p>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          <input
            type="checkbox"
            class="accent-accent"
            :checked="settings?.gold_stars_enabled === true"
            @change="setGoldStars({ gold_stars_enabled: ($event.target as HTMLInputElement).checked })"
          />
          Enable gold stars
        </label>
        <p class="text-ash text-xs mt-1 ml-6">
          A 🌟 members give to something really good — a few a week each, never on their own
          words, and everyone can see who gave one. Off, the button, the stars already given
          and the gold-star badges are all hidden.
        </p>
        <label v-if="settings?.gold_stars_enabled" class="block mt-3 ml-6">
          <span class="block text-vellum text-xs uppercase tracking-wide mb-1">
            Gold stars per member, per week
          </span>
          <input
            type="number"
            min="1"
            max="21"
            :value="settings?.gold_stars_per_week ?? 3"
            class="w-24 px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @change="setGoldStarsPerWeek(($event.target as HTMLInputElement).value)"
          />
          <span class="block text-ash text-xs mt-1">
            Counted over the last seven days, so a star comes back a week after it was given.
            Fewer than one a day keeps a star meaning something.
          </span>
        </label>
      </div>

      <div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          <input
            type="checkbox"
            class="accent-accent"
            :checked="settings?.voice_enabled === true"
            @change="setVoiceEnabled(($event.target as HTMLInputElement).checked)"
          />
          Enable voice channels (huddle calls in chat)
        </label>
        <p class="text-ash text-xs mt-1 ml-6">
          Adds a “Call” option to every chat channel. Calls are peer-to-peer (browser-to-browser) —
          no media server runs; audio never touches this app. Leave off if you don’t want it.
        </p>
        <div v-if="settings?.voice_enabled" class="mt-3 ml-6 max-w-md space-y-3">
          <!-- Video and screen share are tracks on the same call, so they live
               under the voice toggle rather than in cards of their own. Both
               start off: turning a community's calls from audio to video
               changes what every member's connection is asked to carry. -->
          <label class="flex items-center gap-2 text-sm text-parchment">
            <input
              type="checkbox"
              class="accent-accent"
              :checked="settings?.video_enabled === true"
              @change="setCallFlag('video_enabled', ($event.target as HTMLInputElement).checked)"
            />
            Allow cameras in calls
          </label>
          <p class="text-ash text-xs ml-6">
            Sent at 360p, 15fps — a face in a tile, not a broadcast. Because calls are
            peer-to-peer, everyone sends their own picture to everyone else: a call of
            {{ settings?.video_max_participants ?? 6 }} costs each person about
            {{ ((settings?.video_max_participants ?? 6) - 1) * 0.35 }} Mbps upload.
          </p>
          <label class="block ml-6">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">
              Most people in a video call
            </span>
            <input
              type="number"
              min="2"
              max="12"
              :value="settings?.video_max_participants ?? 6"
              class="w-24 px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @change="setCallCap('video_max_participants', ($event.target as HTMLInputElement).value)"
            />
            <span class="block text-ash text-xs mt-1">
              Past this, cameras stay off and the call carries on with audio. 12 is the
              ceiling — beyond it a peer-to-peer call stops being viable on a home
              connection.
            </span>
          </label>

          <label class="flex items-center gap-2 text-sm text-parchment">
            <input
              type="checkbox"
              class="accent-accent"
              :checked="settings?.screenshare_enabled === true"
              @change="setCallFlag('screenshare_enabled', ($event.target as HTMLInputElement).checked)"
            />
            Allow screen sharing
          </label>
          <p class="text-ash text-xs ml-6">
            One person at a time, and watching is opt-in. The presenter sends a separate copy
            to each viewer, so the limit below is about THEIR upload, not this server's —
            a game at 720p costs them roughly 2&nbsp;Mbps per person watching.
          </p>
          <label class="block ml-6">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">
              Most people watching a share
            </span>
            <input
              type="number"
              min="1"
              max="8"
              :value="settings?.screenshare_max_viewers ?? 3"
              class="w-24 px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @change="setCallCap('screenshare_max_viewers', ($event.target as HTMLInputElement).value)"
            />
            <span class="block text-ash text-xs mt-1">
              Anyone beyond this is told the share is full rather than being let in to
              stall it for everybody.
            </span>
          </label>

          <hr class="border-pewter" />
          <p class="text-ash text-xs">
            Connection servers help two browsers find a path to each other.
            <span class="text-vellum">STUN</span> discovers each peer’s public address — free,
            and enough for most home networks. <span class="text-vellum">TURN</span> is an optional
            relay for the few that can’t connect directly (strict/symmetric NATs); audio still stays
            encrypted end-to-end. Public STUN is filled in by default, so you can leave this as-is
            to start.
          </p>

          <label class="block">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">STUN servers</span>
            <textarea
              v-model="voiceForm.voice_stun_urls"
              rows="2"
              placeholder="stun:stun.l.google.com:19302"
              class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment placeholder-ash text-sm font-mono focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            ></textarea>
            <span class="block text-ash text-xs mt-1">One URL per line. Blank = use public STUN.</span>
          </label>

          <BaseInput
            v-model="voiceForm.voice_turn_url"
            label="TURN URL (optional)"
            placeholder="turn:turn.example.com:3478"
          />
          <BaseInput
            v-model="voiceForm.voice_turn_realm"
            label="TURN realm (optional)"
            placeholder="example.com"
          />
          <BaseInput
            v-model="voiceForm.voice_turn_secret"
            type="password"
            label="TURN shared secret (optional)"
            autocomplete="off"
            :placeholder="settings?.voice_turn_secret_set ? 'Saved — type to replace' : 'use-auth-secret value'"
          />
          <p class="text-ash text-xs">
            To self-host TURN, run <span class="font-mono">coturn</span> on a VPS with
            <span class="font-mono">use-auth-secret</span> and paste the same secret here. The secret
            stays on the server and is only used to mint short-lived per-user credentials — it’s
            never sent to browsers. Step-by-step instructions are in
            <span class="font-mono">docs/turn-server-setup.md</span> in the repository.
          </p>

          <BaseButton :disabled="savingVoice" @click="saveVoiceIce">
            {{ savingVoice ? "Saving…" : "Save connection servers" }}
          </BaseButton>
        </div>
      </div>

      <!-- Email (SMTP) -->
      <form class="border-t border-pewter pt-4 space-y-3" @submit.prevent="saveSmtp">
        <h2 class="text-parchment text-sm font-medium">Email (SMTP)</h2>
        <p class="text-ash text-xs">
          Used to confirm new members' email addresses, for password resets, and for digests.
          Email is the most basic protection for registration: once it is set up, every new account
          has to confirm a real inbox before it can sign in.
        </p>
        <p class="text-ash text-xs">
          With the host blank, email is off. New accounts are let in without confirming anything,
          accounts that never confirmed are let in at their next sign-in, and password-reset links
          only appear in the server log.
        </p>
        <div class="grid sm:grid-cols-2 gap-3">
          <BaseInput v-model="smtpForm.smtp_host" label="Host" placeholder="smtp.example.com" />
          <label class="block">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">Port</span>
            <input
              v-model.number="smtpForm.smtp_port"
              type="number"
              class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </label>
          <BaseInput v-model="smtpForm.smtp_username" label="Username" autocomplete="off" />
          <BaseInput
            v-model="smtpForm.smtp_password"
            type="password"
            label="Password"
            autocomplete="new-password"
            :placeholder="settings?.smtp_password_set ? '•••••••• (saved)' : ''"
          />
          <BaseInput v-model="smtpForm.smtp_from" label="From address" placeholder="Roundtable <noreply@example.com>" />
        </div>
        <label class="flex items-center gap-2 text-sm text-parchment">
          <input v-model="smtpForm.smtp_use_tls" type="checkbox" class="accent-accent" />
          Use STARTTLS
        </label>
        <div class="flex items-center gap-3">
          <BaseButton type="submit" :disabled="savingSmtp">{{ savingSmtp ? "Saving…" : "Save email settings" }}</BaseButton>
          <BaseButton
            type="button"
            variant="ghost"
            :disabled="testing || !settings?.smtp_host"
            @click="sendTest"
          >
            {{ testing ? "Sending…" : "Send test email" }}
          </BaseButton>
          <span v-if="testResult" class="text-xs" :class="testOk ? 'text-moss' : 'text-error'">{{ testResult }}</span>
        </div>
        <p class="text-ash text-[11px]">Test uses the saved settings — save first, then send a test to yourself.</p>
      </form>

      <!-- External login providers (OIDC SSO registry) -->
      <div class="border-t border-pewter pt-4 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-parchment text-sm font-medium">External login providers</h2>
          <span class="text-[10px] uppercase tracking-wide text-ash">{{ authProviders.length }} configured</span>
        </div>
        <p class="text-ash text-xs">
          Add an OIDC provider (Google, or any issuer) or Patreon to show a “Continue with …” button on the
          sign-in page. Register the callback URL shown on each card in the provider’s console.
        </p>

        <p v-if="authProviders.length === 0" class="text-ash text-xs italic">No providers yet — add one below.</p>
        <ul class="space-y-3">
          <li v-for="p in authProviders" :key="p.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
            <div class="flex items-center gap-2">
              <span class="text-parchment text-sm font-medium">{{ p.display_name }}</span>
              <span class="text-[10px] text-ash">({{ p.slug }})</span>
              <span
                class="text-[10px] uppercase tracking-wide"
                :class="p.enabled ? 'text-moss' : 'text-ash'"
              >{{ p.enabled ? "enabled" : "disabled" }}</span>
            </div>
            <div class="space-y-2">
              <BaseInput v-if="p.kind === 'oidc'" v-model="p.issuer" label="Issuer URL" autocomplete="off" />
              <BaseInput v-model="p.client_id" label="Client ID" autocomplete="off" />
              <BaseInput
                v-model="providerSecretEntry[p.id]"
                type="password"
                label="Client secret"
                autocomplete="new-password"
                :placeholder="p.client_secret_set ? '•••••••• (saved)' : ''"
              />
              <BaseInput v-model="p.scopes" label="Scopes" autocomplete="off" />
              <p class="text-ash text-[11px]">
                Callback URL (register this in the provider):
                <code class="text-vellum break-all">{{ callbackUrl(p.slug) }}</code>
              </p>
            </div>
            <div class="flex items-center gap-3 flex-wrap">
              <BaseButton type="button" :disabled="providerBusy === p.id" @click="saveProvider(p)">
                {{ providerBusy === p.id ? "Saving…" : "Save" }}
              </BaseButton>
              <label class="flex items-center gap-2 text-xs text-vellum">
                <input
                  type="checkbox"
                  class="accent-accent"
                  :checked="p.enabled"
                  @change="toggleProvider(p, ($event.target as HTMLInputElement).checked)"
                />
                Enabled
              </label>
              <button
                type="button"
                class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
                @click="deleteProvider(p)"
              >
                Delete
              </button>
            </div>
          </li>
        </ul>

        <form class="rounded-md border border-pewter bg-obsidian p-3 space-y-3" @submit.prevent="createProvider">
          <div class="flex items-center gap-3 flex-wrap">
            <h3 class="text-parchment text-xs font-medium">Add a provider</h3>
            <button type="button" class="text-[11px] text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="applyPreset('google')">Google preset</button>
            <button type="button" class="text-[11px] text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="applyPreset('patreon')">Patreon</button>
            <button type="button" class="text-[11px] text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="applyPreset('generic')">Generic OIDC</button>
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <BaseInput v-model="newProvider.display_name" label="Display name" placeholder="Google" autocomplete="off" />
            <BaseInput v-model="newProvider.slug" label="Slug" placeholder="google" autocomplete="off" />
          </div>
          <BaseInput
            v-if="newProvider.kind === 'oidc'"
            v-model="newProvider.issuer"
            label="Issuer URL"
            placeholder="https://accounts.google.com"
            autocomplete="off"
          />
          <p v-else class="text-ash text-[11px]">
            Patreon isn’t OpenID Connect, so there is no issuer to enter. Create a client at
            patreon.com/portal/registration/register-clients and paste its ID and secret here.
          </p>
          <div class="grid gap-3 sm:grid-cols-2">
            <BaseInput v-model="newProvider.client_id" label="Client ID" autocomplete="off" />
            <BaseInput v-model="newProvider.client_secret" type="password" label="Client secret" autocomplete="new-password" />
          </div>
          <BaseInput v-model="newProvider.scopes" label="Scopes" placeholder="openid email profile" autocomplete="off" />
          <p v-if="newProvider.slug" class="text-ash text-[11px]">
            Callback URL: <code class="text-vellum break-all">{{ callbackUrl(newProvider.slug) }}</code>
          </p>
          <p v-if="providerError" class="text-error text-xs" role="alert">{{ providerError }}</p>
          <BaseButton type="submit" :disabled="creatingProvider">{{ creatingProvider ? "Adding…" : "Add provider" }}</BaseButton>
        </form>
      </div>

      <!-- What each Patreon tier grants here; shown once Patreon is a provider above. -->
      <AdminPatreon />

      <!-- Branding: per-instance brand colors (override the --fs-* accent tokens). -->
      <div class="border-t border-pewter pt-4 space-y-3">
        <h2 class="text-parchment text-sm font-medium">Branding</h2>
        <p class="text-ash text-xs">
          What your community is called, and the colors it wears. Colors recolor the whole interface
          live, in both light and dark themes — leave a color blank to use the default.
        </p>

        <div class="space-y-4">
          <!-- First, because it is the one people came here to change, and the
               only field in this card that is not optional. -->
          <div>
            <!-- BaseInput owns the label so the `for`/`id` pair is its own
                 generated one — passing an id to the component would land on
                 the wrapping div and associate the label with nothing. -->
            <BaseInput
              v-model="brandForm.site_name"
              label="Community name"
              placeholder="Roundtable"
              autocomplete="off"
              :maxlength="SITE_NAME_MAX"
              :error="siteNameOk ? undefined : siteNameError"
            />
            <p v-if="siteNameOk" class="mt-1 text-ash text-[11px]">
              Heads the sidebar, and names the section your community's own channels sit under.
            </p>
          </div>

          <div>
            <label class="block text-vellum text-xs uppercase tracking-wide mb-1">Accent — buttons, links, active state</label>
            <div class="flex items-center gap-2">
              <input
                type="color"
                :value="effectiveAccent"
                @input="brandForm.brand_accent = ($event.target as HTMLInputElement).value"
                aria-label="Accent color"
                class="h-9 w-12 shrink-0 rounded border border-pewter bg-obsidian p-0.5 cursor-pointer"
              />
              <BaseInput v-model="brandForm.brand_accent" placeholder="#34a877 (default)" autocomplete="off" class="flex-1" />
            </div>
            <p class="mt-1 text-[11px]" :class="accentOk ? 'text-moss' : 'text-warning'">
              Contrast — on dark {{ accentContrast.dark }} · on light {{ accentContrast.light }} · text-on-accent {{ accentContrast.oncolor }}<span v-if="!accentOk"> · dips below AA (4.5:1) somewhere — try a bit deeper</span>
            </p>
          </div>

          <div>
            <label class="block text-vellum text-xs uppercase tracking-wide mb-1">Secondary — tags, hot, hashtags</label>
            <div class="flex items-center gap-2">
              <input
                type="color"
                :value="effectiveSecondary"
                @input="brandForm.brand_secondary = ($event.target as HTMLInputElement).value"
                aria-label="Secondary color"
                class="h-9 w-12 shrink-0 rounded border border-pewter bg-obsidian p-0.5 cursor-pointer"
              />
              <BaseInput v-model="brandForm.brand_secondary" placeholder="#3fd8c8 (default)" autocomplete="off" class="flex-1" />
            </div>
          </div>
        </div>

        <div class="flex items-center gap-3">
          <BaseButton type="button" :disabled="savingBrand || !siteNameOk" @click="saveBrand">{{ savingBrand ? "Saving…" : "Save branding" }}</BaseButton>
          <!-- Colors only — see resetBrand. -->
          <BaseButton type="button" variant="ghost" :disabled="savingBrand" @click="resetBrand">Reset colors</BaseButton>
        </div>
      </div>

      <p v-if="loadingSettings" class="text-ash text-xs">Loading…</p>
    </section>

    <!-- ───────────────────────────── Rooms ───────────────────────────── -->
    <!-- The community's own standing rooms. A space's channels are managed
         from the space, so this tab does not reach them. -->
    <AdminRooms v-else-if="tab === 'rooms'" :directory="directory" />

    <!-- ───────────────────────────── Rules ───────────────────────────── -->
    <section v-else-if="tab === 'rules'" class="space-y-4">
      <p class="text-ash text-xs">
        Community rules members can read anytime. Editing any rule re-shows the “rules updated” banner;
        highlighted rules also appear in the right rail.
      </p>
      <form class="space-y-2 bg-iron border border-pewter rounded-md p-3" @submit.prevent="createRule">
        <BaseInput v-model="newRuleTitle" placeholder="Rule title…" aria-label="New rule title" />
        <textarea
          v-model="newRuleBody"
          rows="3"
          placeholder="Rule details (optional)"
          aria-label="New rule body"
          class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        ></textarea>
        <div class="flex items-center justify-between gap-2">
          <label class="flex items-center gap-2 text-xs text-vellum">
            <input v-model="newRuleHighlighted" type="checkbox" class="accent-accent" />
            Highlight in the right rail
          </label>
          <BaseButton type="submit" :disabled="!newRuleTitle.trim() || creatingRule">Add rule</BaseButton>
        </div>
      </form>

      <p v-if="loadingRules && rules.length === 0" class="text-ash text-sm">Loading rules…</p>
      <p v-else-if="!loadingRules && rules.length === 0" class="text-ash text-sm">No rules yet.</p>

      <ul class="space-y-3">
        <li v-for="(r, i) in rules" :key="r.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="flex gap-2">
            <div class="flex flex-col">
              <button
                type="button"
                class="text-xs text-vellum hover:text-parchment disabled:opacity-30 disabled:hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded leading-none"
                :disabled="i === 0"
                aria-label="Move rule up"
                title="Move up"
                @click="moveRule(r, -1)"
              >▲</button>
              <button
                type="button"
                class="text-xs text-vellum hover:text-parchment disabled:opacity-30 disabled:hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded leading-none"
                :disabled="i === rules.length - 1"
                aria-label="Move rule down"
                title="Move down"
                @click="moveRule(r, 1)"
              >▼</button>
            </div>
            <span class="text-ash text-sm tabular-nums pt-1 select-none">{{ i + 1 }}.</span>
            <input
              v-model="r.title"
              class="flex-1 bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Rule title"
              @keyup.enter="saveRule(r)"
            />
            <button type="button" class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="saveRule(r)">Save</button>
            <button type="button" class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="deleteRule(r)">Delete</button>
          </div>
          <textarea
            v-model="r.body"
            rows="2"
            class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            aria-label="Rule body"
            placeholder="Rule details (optional)"
          ></textarea>
          <label class="flex items-center gap-2 text-xs text-vellum">
            <input
              type="checkbox"
              class="accent-accent"
              :checked="r.highlighted"
              @change="toggleHighlight(r, ($event.target as HTMLInputElement).checked)"
            />
            Highlight in the right rail
          </label>
        </li>
      </ul>
    </section>

    <!-- ────────────────────────── Announcements ────────────────────────── -->
    <!-- Its own component rather than a fourteenth section inline: this view is
         already 2,600 lines, and a tab that owns a form, a preview and three
         lists is exactly the size that should not be pasted into it. -->
    <AdminAnnouncements v-else-if="tab === 'announcements'" />

    <!-- ───────────────────────────── Logs ───────────────────────────── -->
    <!-- Loads itself, like AdminRooms: nothing else on this screen wants the
         log, and fetching it with the console would put a hundred rows behind
         every visit to Users. -->
    <AdminLogs v-else-if="tab === 'logs'" />

    <!-- ───────────────────────────── Emoji ───────────────────────────── -->
    <section v-else-if="tab === 'emoji'" class="space-y-4">
      <!-- One button, and the work happens in a dialog. Adding an emoji is
           occasional; the LIST is what this tab is, so the list gets the
           room. -->
      <div class="flex items-center justify-between gap-2">
        <p class="text-ash text-xs">
          Reaction emoji this community can use, by <code>:shortcode:</code>.
        </p>
        <BaseButton type="button" @click="openEmojiDialog">Add emoji</BaseButton>
      </div>
      <p v-if="emojiError && !emojiDialogOpen" class="text-error text-xs" role="alert">{{ emojiError }}</p>

      <p v-if="emojis.length === 0" class="text-ash text-sm">No custom emoji yet.</p>
      <ul v-else class="grid grid-cols-2 sm:grid-cols-3 gap-2">
        <li v-for="e in emojis" :key="e.id" class="flex items-center gap-2 px-3 py-2 rounded-md border border-pewter bg-iron">
          <img :src="e.url" :alt="e.shortcode" class="w-7 h-7 object-contain shrink-0" />
          <div class="min-w-0 flex-1">
            <p class="text-parchment text-xs truncate">:{{ e.shortcode }}:</p>
            <p v-if="e.animated" class="text-ash text-[10px]">animated</p>
          </div>
          <button type="button" class="text-ash hover:text-error text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="deleteEmoji(e)">Delete</button>
        </li>
      </ul>

      <BaseModal
        v-if="emojiDialogOpen"
        label="Add a custom emoji"
        title="Add a custom emoji"
        size="sm"
        @close="closeEmojiDialog"
      >
        <form class="p-4 space-y-4" @submit.prevent="uploadEmoji">
          <!-- The picture first: it is the thing being added, and the shortcode
               is a name FOR it. Asking for the name first inverts that. -->
          <label class="block">
            <span class="text-vellum text-xs">Image</span>
            <input
              ref="emojiFileInput"
              type="file"
              accept="image/*"
              class="mt-1 block w-full text-xs text-vellum"
              @change="onEmojiFile"
            />
            <span class="block text-ash text-[11px] mt-1">
              A GIF, APNG or animated WebP stays animated — everything is resized to 128px
              and re-encoded as WebP.
            </span>
          </label>

          <div v-if="emojiPreview" class="flex items-center gap-3">
            <img :src="emojiPreview" alt="" class="w-10 h-10 object-contain rounded bg-obsidian p-1" />
            <p class="text-ash text-xs">
              Reactions render it about this size.
            </p>
          </div>

          <label class="block">
            <span class="text-vellum text-xs">Shortcode</span>
            <BaseInput
              v-model="newEmojiCode"
              placeholder="partyblob"
              aria-label="Emoji shortcode"
              class="mt-1"
            />
            <!-- Says the rule and shows the result, rather than hiding both in a
                 placeholder that vanishes the moment somebody types. -->
            <span class="block text-ash text-[11px] mt-1">
              Letters, numbers and underscores. Typed as
              <code class="text-vellum">:{{ newEmojiCode.trim().toLowerCase() || "shortcode" }}:</code>
            </span>
          </label>

          <label class="block">
            <span class="text-vellum text-xs">Label <span class="text-ash">(optional)</span></span>
            <BaseInput
              v-model="newEmojiName"
              placeholder="Party blob"
              aria-label="Emoji label"
              class="mt-1"
            />
          </label>

          <p v-if="emojiError" class="text-error text-xs" role="alert">{{ emojiError }}</p>

          <div class="flex justify-end gap-2">
            <BaseButton type="button" variant="ghost" @click="closeEmojiDialog">Cancel</BaseButton>
            <BaseButton type="submit" :disabled="!newEmojiCode.trim() || !emojiFile || uploadingEmoji">
              {{ uploadingEmoji ? "Adding…" : "Add emoji" }}
            </BaseButton>
          </div>
        </form>
      </BaseModal>
    </section>

    <!-- ───────────────────────────── Roles ───────────────────────────── -->
    <section v-else-if="tab === 'roles'" class="space-y-4">
      <p class="text-ash text-xs">
        Roles are titles members wear as a badge, and grant capabilities. Admins always hold every capability.
      </p>
      <form class="flex gap-2 items-center" @submit.prevent="createRole">
        <BaseInput v-model="newRoleName" placeholder="New role / title…" aria-label="Role name" class="flex-1" />
        <input v-model="newRoleColor" type="color" class="w-9 h-9 rounded bg-obsidian border border-pewter shrink-0" aria-label="Role color" />
        <BaseButton type="submit" :disabled="!newRoleName.trim() || creatingRole">Create</BaseButton>
      </form>

      <p v-if="roles.length === 0" class="text-ash text-sm">No roles yet.</p>
      <ul class="space-y-3">
        <li v-for="r in roles" :key="r.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="flex items-center gap-2">
            <span class="inline-flex items-center rounded-full px-1.5 text-[10px] font-medium shrink-0" :style="{ backgroundColor: r.color + '33', color: r.color, border: `1px solid ${r.color}` }">{{ r.name }}</span>
            <input
              v-model="r.name"
              class="flex-1 bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Role name"
              @keyup.enter="saveRole(r)"
            />
            <input v-model="r.color" type="color" class="w-8 h-8 rounded bg-obsidian border border-pewter shrink-0" aria-label="Role color" @change="saveRole(r)" />
            <button type="button" class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="saveRole(r)">Save</button>
            <button type="button" class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="deleteRole(r)">Delete</button>
          </div>

          <label class="flex items-start gap-2 text-xs text-vellum">
            <input
              type="checkbox"
              class="accent-accent mt-0.5"
              :checked="r.mentionable"
              @change="toggleMentionable(r, ($event.target as HTMLInputElement).checked)"
            />
            <span>
              Members can <span class="text-parchment">@{{ r.name }}</span> to notify everyone
              holding it.
              <span class="text-ash">
                Turn this off for a role most of the community has — otherwise mentioning it
                reaches everybody, which is the one thing this instance deliberately has no
                button for.
              </span>
            </span>
          </label>

          <div class="flex flex-wrap gap-3">
            <label v-for="cap in capabilityList" :key="cap" class="flex items-center gap-1 text-xs text-vellum">
              <input
                type="checkbox"
                class="accent-accent"
                :checked="r.capabilities.includes(cap)"
                @change="toggleCap(r, cap, ($event.target as HTMLInputElement).checked)"
              />
              {{ CAP_LABELS[cap] ?? cap }}
            </label>
          </div>

          <PeopleChips
            :people="r.members"
            :candidates="nonRoleMembers(r)"
            empty-text="No members."
            remove-verb="Remove"
            add-label="Assign member"
            @add="addRoleMember(r, $event)"
            @remove="removeRoleMember(r, $event)"
          />
        </li>
      </ul>
    </section>

    <!-- ───────────────────────────── Badges ───────────────────────────── -->
    <section v-else-if="tab === 'badges'" class="space-y-4">
      <p class="text-ash text-xs">
        Badges members earn. Built-in badges are awarded automatically (streaks, levels, taste); you can also
        create custom badges and award them by hand. Built-in badges can be restyled but not deleted.
      </p>

      <form class="space-y-2 bg-iron border border-pewter rounded-md p-3" @submit.prevent="createBadge">
        <div class="flex gap-2">
          <BaseInput v-model="newBadge.name" placeholder="Badge name" aria-label="Badge name" class="flex-1" />
          <BaseInput v-model="newBadge.icon" placeholder="🏅" aria-label="Badge icon" class="w-16" />
          <input v-model="newBadge.color" type="color" class="w-9 h-9 rounded bg-obsidian border border-pewter shrink-0" aria-label="Badge color" />
        </div>
        <BaseInput v-model="newBadge.description" placeholder="Description (optional)" aria-label="Badge description" />
        <BaseButton type="submit" :disabled="!newBadge.name.trim() || creatingBadge">
          {{ creatingBadge ? "Creating…" : "Create badge" }}
        </BaseButton>
      </form>

      <p v-if="badges.length === 0" class="text-ash text-sm">No badges yet.</p>
      <ul v-else class="space-y-3">
        <li v-for="b in badges" :key="b.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="flex items-center gap-2">
            <span
              class="inline-flex items-center gap-1 rounded-full px-1.5 text-[10px] font-medium shrink-0"
              :style="{ backgroundColor: b.color + '33', color: b.color, border: `1px solid ${b.color}` }"
            >
              <span aria-hidden="true">{{ b.icon }}</span>{{ b.name }}
            </span>
            <input
              v-model="b.name"
              class="flex-1 min-w-0 bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Badge name"
              @keyup.enter="saveBadge(b)"
            />
            <input
              v-model="b.icon"
              class="w-12 bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-center text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Badge icon"
              @keyup.enter="saveBadge(b)"
            />
            <input v-model="b.color" type="color" class="w-8 h-8 rounded bg-obsidian border border-pewter shrink-0" aria-label="Badge color" @change="saveBadge(b)" />
            <button type="button" class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="saveBadge(b)">Save</button>
            <button v-if="!b.is_auto" type="button" class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1" @click="deleteBadge(b)">Delete</button>
            <span class="text-ash text-[10px] shrink-0">{{ b.is_auto ? "auto" : "custom" }}</span>
          </div>

          <input
            v-model="b.description"
            placeholder="Description"
            class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            aria-label="Badge description"
            @keyup.enter="saveBadge(b)"
          />

          <PeopleChips
            :people="badgeHolders(b)"
            :candidates="nonHolders(b)"
            empty-text="No holders."
            remove-verb="Revoke from"
            add-label="Award to member"
            @add="awardBadge(b, $event)"
            @remove="revokeBadge(b, $event)"
          />
        </li>
      </ul>
    </section>

    <!-- ─────────────────────────── Engagement ─────────────────────────── -->
    <section v-else-if="tab === 'engagement'" class="space-y-4">
      <p class="text-ash text-xs">
        Tune the engagement engine. Changes apply on the next recompute; the interval itself takes effect on the
        following cycle. Levels and badges never decay regardless of these values.
      </p>
      <div v-if="engagement" class="space-y-5">
        <!-- Grouped because the engine now spans two very different clocks —
             durable posts and live chat — and a flat grid of thirty numbers
             gives no clue which knob affects which. -->
        <div v-for="g in engGroups" :key="g.title" class="space-y-2">
          <div>
            <h3 class="text-parchment text-sm font-medium">{{ g.title }}</h3>
            <p class="text-ash text-xs">{{ g.hint }}</p>
          </div>
          <div class="grid sm:grid-cols-2 gap-3">
            <label v-for="f in g.fields" :key="f.key" class="block">
              <span class="block text-vellum text-xs mb-1">{{ f.label }}</span>
              <input
                v-model.number="engagement[f.key]"
                type="number"
                :step="f.step"
                min="0"
                class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
            </label>
          </div>
        </div>
        <label class="block">
          <span class="block text-vellum text-xs mb-1">
            Level curve — standing thresholds, comma-separated. Past the last one, each level costs the growth
            factor × the one before; a growth of 1 makes the last listed level the top.
          </span>
          <input
            v-model="engLevels"
            class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            placeholder="0, 25, 75, 175, …"
          />
        </label>
        <div class="flex items-center gap-3">
          <BaseButton :disabled="savingEng" @click="saveEngagement">{{ savingEng ? "Saving…" : "Save" }}</BaseButton>
          <span v-if="engSaved" class="text-moss text-xs">Saved — applies next recompute.</span>
        </div>
      </div>
      <p v-else class="text-ash text-sm">Loading…</p>
    </section>

    <!-- ────────────────────────── Group proposals ──────────────────────── -->
    <section v-else-if="tab === 'groups'" class="space-y-4">
      <p class="text-ash text-sm">
        Groups members have proposed. The job here is mostly comparative — if one
        of these is already covered by a group that exists, saying so (and pointing
        at it) keeps the community from splitting in two.
      </p>

      <p v-if="loadingPending" class="text-ash text-sm">Loading…</p>
      <p v-else-if="pendingGroups.length === 0" class="text-ash text-sm">
        Nothing waiting for review.
      </p>

      <ul v-else class="space-y-3">
        <li
          v-for="g in pendingGroups"
          :key="g.id"
          class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2"
        >
          <div class="flex items-baseline gap-2 flex-wrap">
            <h3 class="text-parchment font-medium">{{ g.name }}</h3>
            <span class="text-ash text-xs">
              by {{ g.created_by?.display_name ?? "someone" }} ·
              {{ g.visibility === "public" ? "listed" : "hidden" }} ·
              {{ JOIN_POLICY_LABEL[g.join_policy] }}
            </span>
          </div>
          <p class="text-vellum text-sm whitespace-pre-line">{{ g.description }}</p>

          <!-- The comparison, in front of the reviewer rather than something
               they have to go looking for. -->
          <div v-if="g.similar.length" class="rounded border border-secondary/40 bg-secondary/5 p-2">
            <p class="text-secondary text-xs mb-1">Already exists?</p>
            <ul class="space-y-1">
              <li v-for="s in g.similar" :key="s.id" class="text-xs">
                <router-link :to="`/groups/${s.id}`" class="text-accent hover:underline">
                  {{ s.name }}
                </router-link>
                <span v-if="s.description" class="text-ash"> — {{ s.description }}</span>
              </li>
            </ul>
          </div>
          <p v-else class="text-ash text-xs">Nothing similar in the directory.</p>

          <div class="flex items-center gap-2 flex-wrap">
            <BaseButton :disabled="reviewingId === g.id" @click="reviewGroup(g, true)">
              Approve
            </BaseButton>
            <input
              v-model="rejectReasons[g.id]"
              type="text"
              maxlength="500"
              placeholder="Reason (required to reject)"
              class="flex-1 min-w-[12rem] px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <BaseButton
              variant="ghost"
              :disabled="reviewingId === g.id || !(rejectReasons[g.id] || '').trim()"
              @click="reviewGroup(g, false)"
            >
              Reject
            </BaseButton>
          </div>
        </li>
      </ul>
    </section>

    <!-- ───────────────────────────── Reports ───────────────────────────── -->
    <section v-else-if="tab === 'reports'" class="space-y-4">
      <div class="flex items-center gap-2">
        <label class="text-vellum text-xs" for="report-status">Show</label>
        <select
          id="report-status"
          v-model="reportStatus"
          class="bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @change="loadReports()"
        >
          <option value="open">Open</option>
          <option value="resolved">Resolved</option>
          <option value="dismissed">Dismissed</option>
        </select>
      </div>

      <p v-if="loadingReports && reports.length === 0" class="text-ash text-sm">Loading reports…</p>
      <p v-else-if="!loadingReports && reports.length === 0" class="text-ash text-sm">No {{ reportStatus }} reports.</p>

      <ul class="space-y-3">
        <li v-for="r in reports" :key="r.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="flex items-center justify-between gap-2 flex-wrap text-xs">
            <div class="text-vellum">
              <span class="text-parchment font-medium capitalize">{{ r.category }}</span>
              · {{ TARGET_LABELS[r.target_type] ?? r.target_type }}
              · by {{ r.reporter?.display_name ?? "unknown" }}
              · {{ relativeTime(r.created_at) }}
            </div>
            <span v-if="r.status !== 'open'" class="text-ash capitalize">
              {{ r.status }}{{ r.resolved_by ? ` by ${r.resolved_by.display_name}` : "" }}
            </span>
          </div>

          <p v-if="r.rule" class="text-xs text-vellum">
            Cited rule: <span class="text-parchment">{{ r.rule.title }}</span>
          </p>
          <p v-if="r.note" class="text-ash text-xs italic">“{{ r.note }}”</p>

          <div v-if="r.target" class="rounded border border-pewter/60 bg-obsidian p-2">
            <div class="text-xs text-ash mb-1">
              by {{ r.target.author?.display_name ?? "unknown" }}
              <span v-if="r.target.removed" class="text-error">· already removed</span>
            </div>
            <EmojiHtml class="text-parchment text-sm break-words" :html="r.target.body_html ?? ''" />
          </div>
          <p v-else class="text-ash text-xs italic">Content no longer available.</p>

          <div class="flex items-center gap-4 text-xs">
            <button
              v-if="r.status === 'open'"
              type="button"
              class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="setReportStatus(r, 'resolved')"
            >
              Mark resolved
            </button>
            <button
              v-if="r.status === 'open'"
              type="button"
              class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="setReportStatus(r, 'dismissed')"
            >
              Dismiss
            </button>
            <button
              v-else
              type="button"
              class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="setReportStatus(r, 'open')"
            >
              Reopen
            </button>
            <button
              v-if="r.target && !r.target.removed"
              type="button"
              class="text-error hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="removeReported(r)"
            >
              Remove content
            </button>
            <button
              v-if="r.target && r.target.removed"
              type="button"
              class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="restoreReported(r)"
            >
              Restore content
            </button>
            <button
              v-if="r.target?.author && r.target.author.id !== selfId && session.can('moderate_users')"
              type="button"
              class="text-error hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="suspendTarget = {
                id: r.target.author.id,
                name: r.target.author.display_name,
                reportId: r.id,
              }"
            >
              Suspend author
            </button>
          </div>
        </li>
      </ul>
    </section>

    <!-- ───────────────────────────── Appeals ───────────────────────────── -->
    <section v-else-if="tab === 'appeals'" class="space-y-4">
      <p v-if="loadingAppeals && appeals.length === 0" class="text-ash text-sm">Loading appeals…</p>
      <p v-else-if="!loadingAppeals && appeals.length === 0" class="text-ash text-sm">No open appeals.</p>
      <ul class="space-y-3">
        <li v-for="a in appeals" :key="a.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="text-xs text-vellum">
            <span class="text-parchment font-medium">{{ a.user?.display_name ?? "unknown" }}</span>
            · {{ relativeTime(a.created_at) }}
            <span v-if="!a.still_suspended" class="text-moss">· already reinstated</span>
          </div>
          <p class="text-parchment text-sm break-words whitespace-pre-line">{{ a.message }}</p>
          <!-- What is being appealed. Weighing an appeal means weighing it
               against what was actually done and why, and "no report cited" is
               itself a thing the reviewer should weigh. -->
          <div v-if="a.suspension_reason" class="rounded-md border border-pewter/60 bg-obsidian p-2">
            <p class="text-ash text-xs mb-1">Suspended for</p>
            <p class="text-parchment text-sm break-words">{{ a.suspension_reason }}</p>
          </div>
          <SuspensionCitation v-if="a.still_suspended" :cited="a.cited" empty-label="No report cited." />
          <div class="flex items-center gap-4 text-xs">
            <button
              v-if="a.still_suspended"
              type="button"
              class="text-moss hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="reinstateFromAppeal(a)"
            >
              Reinstate (unsuspend)
            </button>
            <button
              type="button"
              class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="dismissAppeal(a)"
            >
              Dismiss
            </button>
          </div>
        </li>
      </ul>
    </section>

    <section v-else-if="tab === 'handles'" class="space-y-4">
      <p v-if="loadingHandles && handleReqs.length === 0" class="text-ash text-sm">Loading requests…</p>
      <p v-else-if="!loadingHandles && handleReqs.length === 0" class="text-ash text-sm">No pending handle requests.</p>
      <ul class="space-y-3">
        <li v-for="r in handleReqs" :key="r.id" class="px-3 py-3 rounded-md border border-pewter bg-iron space-y-2">
          <div class="text-xs text-vellum">
            <span class="text-parchment font-medium">{{ r.requester?.display_name ?? "unknown" }}</span>
            · {{ relativeTime(r.created_at) }}
          </div>
          <p class="text-parchment text-sm break-words">
            <span class="text-ash">@{{ r.requester?.handle ?? "?" }}</span>
            <span class="text-vellum px-1">→</span>
            <span class="font-medium">@{{ r.requested_handle }}</span>
          </p>
          <p v-if="r.note" class="text-ash text-xs break-words whitespace-pre-line">“{{ r.note }}”</p>
          <input
            v-model="rejectNotes[r.id]"
            type="text"
            placeholder="Reason (optional — shown to them if you decline)"
            class="w-full px-3 py-1.5 rounded-md bg-obsidian border border-pewter text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <div class="flex items-center gap-4 text-xs">
            <button
              type="button"
              :disabled="handleBusy === r.id"
              class="text-moss hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded disabled:opacity-50"
              @click="approveHandle(r)"
            >
              Approve
            </button>
            <button
              type="button"
              :disabled="handleBusy === r.id"
              class="text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded disabled:opacity-50"
              @click="rejectHandle(r)"
            >
              Decline
            </button>
          </div>
        </li>
      </ul>
    </section>

    <SuspendDialog
      v-if="suspendTarget"
      :user-id="suspendTarget.id"
      :display-name="suspendTarget.name"
      :report-id="suspendTarget.reportId"
      @close="suspendTarget = null"
      @suspended="onSuspended"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  adminApi,
  type AdminAppeal,
  type AdminBadge,
  type AdminReport,
  type AdminSettings,
  type AdminUser,
  type AuthProvider,
  type DeadJob,
  type EngagementConfig,
  type SettingsPatch,
  type StorageUsage,
  type SweepRun,
} from "../api/admin";
import { emojiApi, type CustomEmoji } from "../api/emoji";
import { groupsApi, type PendingGroup } from "../api/groups";
import type { Rule } from "../api/rules";
import { historyApi } from "../api/history";
import { roleApi, type Role } from "../api/roles";
import { usersApi, type HandleChangeRequest } from "../api/users";
import type { Author } from "../api/posts";
import { ApiError, apiMessage } from "../api/client";
import { formatBytes } from "../api/media";
import { relativeTime } from "../utils/time";
import { DEFAULT_WARN_PERCENT, shouldWarn } from "../utils/diskWarning";
import { useConfigStore } from "../stores/config";
import { useEmojiStore } from "../stores/emoji";
import { useRolesStore } from "../stores/roles";
import { useSessionStore } from "../stores/session";
import AdminAnnouncements from "../components/AdminAnnouncements.vue";
import AdminInsights from "../components/AdminInsights.vue";
import AdminLogs from "../components/AdminLogs.vue";
import AdminPatreon from "../components/AdminPatreon.vue";
import AdminRooms from "../components/AdminRooms.vue";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import BaseModal from "../components/BaseModal.vue";
import EmojiHtml from "../components/EmojiHtml.vue";
import SuspendDialog from "../components/SuspendDialog.vue";
import SuspensionCitation from "../components/SuspensionCitation.vue";
import PeopleChips from "../components/PeopleChips.vue";

const route = useRoute();

// reportId is set only when the suspension was opened FROM a report, which is
// what makes the cited path the easy path. Suspending from the user list stays
// possible and arrives uncited — and the dialog says so.
const suspendTarget = ref<{ id: string; name: string; reportId?: string } | null>(null);
function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString();
}
async function onSuspended() {
  suspendTarget.value = null;
  // Only super-admins can read the user list; a delegated moderator suspends
  // from the Reports queue and has nothing to refresh here.
  if (isSuperAdmin.value) await loadUsers();
}

const session = useSessionStore();
const configStore = useConfigStore();
const selfId = computed(() => session.user?.id ?? null);

const tabs = ["insights", "users", "reports", "appeals", "handles", "groups", "rooms", "rules", "announcements", "emoji", "roles", "badges", "engagement", "logs", "settings"] as const;
type Tab = (typeof tabs)[number];
const TAB_LABELS: Record<Tab, string> = {
  insights: "Insights",
  users: "Users",
  reports: "Reports",
  appeals: "Appeals",
  handles: "Handles",
  groups: "Groups",
  rooms: "Rooms",
  rules: "Rules",
  announcements: "Announcements",
  emoji: "Emoji",
  roles: "Roles",
  badges: "Badges",
  engagement: "Engagement",
  logs: "Logs",
  settings: "Settings",
};
// Tab visibility by capability — sensitive tabs (users/roles/settings) stay
// super-admin only; the rest open to their delegated capability.
const isSuperAdmin = computed(() => session.user?.is_admin === true);
const visibleTabs = computed(() =>
  tabs.filter((t) => {
    if (t === "reports") return isSuperAdmin.value || session.can("moderate_content");
    if (t === "appeals") return isSuperAdmin.value || session.can("moderate_users");
    if (t === "handles") return isSuperAdmin.value || session.can("moderate_users");
    if (t === "groups") return isSuperAdmin.value || session.can("approve_groups");
    if (t === "rooms") return isSuperAdmin.value || session.can("manage_rooms");
    if (t === "rules") return isSuperAdmin.value || session.can("manage_rules");
    // Same capability as Rules: both are the community being addressed by
    // whoever runs it, and a capability minted for one tab would make the roles
    // screen longer without making anything more delegable.
    if (t === "announcements") return isSuperAdmin.value || session.can("manage_rules");
    if (t === "emoji") return isSuperAdmin.value || session.can("manage_emoji");
    // Logs stay super-admin only, with users/roles/settings: the table holds
    // addresses, member ids and tracebacks, which is more than any delegated
    // moderator needs to do their job.
    return isSuperAdmin.value; // insights, users, roles, badges, engagement, logs, settings
  }),
);
// Insights, not Users: the question an owner opens this screen with is
// almost always "how is this going", and a list of accounts answers a
// different, rarer one.
const tab = ref<Tab>("insights");
const error = ref("");

const settings = ref<AdminSettings | null>(null);
const loadingSettings = ref(false);
const regModes = [
  { value: "invite" as const, label: "Invite only", help: "New accounts need a valid invite link." },
  { value: "open" as const, label: "Open", help: "Anyone can register without an invite." },
  { value: "closed" as const, label: "Closed", help: "No new accounts; existing users still sign in." },
];

// Local form state for the SMTP + SSO sections (secrets start blank — a blank
// secret on save leaves the stored one unchanged).
const smtpForm = reactive({
  smtp_host: "",
  smtp_port: 587,
  smtp_username: "",
  smtp_password: "",
  smtp_from: "",
  smtp_use_tls: true,
});
// External OIDC login providers (registry). Each row edits in place; the secret
// entry boxes are kept separate so a blank one leaves the stored secret unchanged.
const authProviders = ref<AuthProvider[]>([]);
const providerSecretEntry = reactive<Record<string, string>>({});
const providerBusy = ref<string | null>(null);
const creatingProvider = ref(false);
const providerError = ref("");
const newProvider = reactive({
  kind: "oidc",
  slug: "",
  display_name: "",
  issuer: "",
  client_id: "",
  client_secret: "",
  scopes: "openid email profile",
});
const voiceForm = reactive({
  voice_stun_urls: "",
  voice_turn_url: "",
  voice_turn_realm: "",
  voice_turn_secret: "",
});
const savingVoice = ref(false);
const savingSmtp = ref(false);
const testing = ref(false);
const testResult = ref("");
const testOk = ref(false);

// ── branding (per-instance brand colors) ──
const DEFAULT_ACCENT = "#34a877";
const DEFAULT_SECONDARY = "#3fd8c8";
const brandForm = reactive({ site_name: "", brand_accent: "", brand_secondary: "" });
// Mirrors the server's rule (SITE_NAME_MAX in admin/routes.py) so the field
// stops at the same place the API would refuse.
const SITE_NAME_MAX = 60;
const siteNameOk = computed(() => brandForm.site_name.trim().length > 0);
const siteNameError = "A community needs a name — this one can't be left blank.";
const savingBrand = ref(false);

function isHexColor(v: string): boolean {
  return /^#[0-9a-fA-F]{6}$/.test(v.trim());
}
const effectiveAccent = computed(() => (isHexColor(brandForm.brand_accent) ? brandForm.brand_accent : DEFAULT_ACCENT));
const effectiveSecondary = computed(() =>
  isHexColor(brandForm.brand_secondary) ? brandForm.brand_secondary : DEFAULT_SECONDARY,
);

// WCAG relative-luminance contrast so an operator sees if their accent stays
// legible on both themes before saving (WCAG AA, 4.5:1) — informative, not a gate.
function relLuminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}
function contrastRatio(a: string, b: string): number {
  const la = relLuminance(a);
  const lb = relLuminance(b);
  const [hi, lo] = la > lb ? [la, lb] : [lb, la];
  return (hi + 0.05) / (lo + 0.05);
}
const DARK_BG = "#0d1016"; // obsidian, dark theme page bg
const LIGHT_BG = "#e6eaf3"; // obsidian, light theme page bg
const ONCOLOR = "#f4f8ff"; // text on solid accent fills
const accentContrast = computed(() => ({
  dark: `${contrastRatio(effectiveAccent.value, DARK_BG).toFixed(1)}:1`,
  light: `${contrastRatio(effectiveAccent.value, LIGHT_BG).toFixed(1)}:1`,
  oncolor: `${contrastRatio(ONCOLOR, effectiveAccent.value).toFixed(1)}:1`,
}));
const accentOk = computed(
  () =>
    contrastRatio(effectiveAccent.value, DARK_BG) >= 4.5 &&
    contrastRatio(effectiveAccent.value, LIGHT_BG) >= 4.5 &&
    contrastRatio(ONCOLOR, effectiveAccent.value) >= 4.5,
);

const users = ref<AdminUser[]>([]);
const userQuery = ref("");
const loadingUsers = ref(false);
const busy = ref<string | null>(null);

const emojiStore = useEmojiStore();
const emojis = ref<CustomEmoji[]>([]);
const newEmojiCode = ref("");
const newEmojiName = ref("");
const emojiFile = ref<File | null>(null);
const emojiFileInput = ref<HTMLInputElement | null>(null);
const uploadingEmoji = ref(false);
const emojiError = ref("");
const emojiDialogOpen = ref(false);
/** An object URL for the chosen file, so somebody sees WHAT they picked before
 *  naming it. Revoked on every replacement and on close — an object URL holds
 *  its blob until it is, and an admin trying five images would pin all five. */
const emojiPreview = ref<string | null>(null);

// Read-only member directory feeds the room/role member pickers (works for
// delegated managers who can't see the super-admin user list).
const directory = ref<Author[]>([]);

const rolesStore = useRolesStore();
const roles = ref<Role[]>([]);
const capabilityList = ref<string[]>([]);
const newRoleName = ref("");
const newRoleColor = ref("#4A5D7E");
const creatingRole = ref(false);
const CAP_LABELS: Record<string, string> = {
  moderate_content: "Moderate content",
  moderate_users: "Moderate users (suspend)",
  manage_rooms: "Manage rooms",
  manage_emoji: "Manage emoji",
  manage_rules: "Manage rules",
};

/** The server's machine-readable `error` key, for the handful of failures a
 *  caller can act on differently. [apiMessage] turns the same failure into
 *  prose for everything else — it lives in api/client.ts now, next to the
 *  apiDetail it is built on. */
function errorCode(e: unknown): string | null {
  if (e instanceof ApiError && e.body && typeof e.body === "object" && "error" in e.body) {
    return String((e.body as { error: unknown }).error);
  }
  return null;
}

// ── users ──
let searchTimer: ReturnType<typeof setTimeout> | undefined;
watch(userQuery, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadUsers, 200);
});

async function loadUsers() {
  loadingUsers.value = true;
  error.value = "";
  try {
    const res = await adminApi.users(userQuery.value.trim() || undefined);
    users.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingUsers.value = false;
  }
}

async function act(u: AdminUser, fn: () => Promise<{ data: AdminUser }>) {
  busy.value = u.id;
  error.value = "";
  try {
    const res = await fn();
    const i = users.value.findIndex((x) => x.id === u.id);
    if (i !== -1) users.value[i] = res.data;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    busy.value = null;
  }
}

// ── settings ──
function syncForms(s: AdminSettings) {
  smtpForm.smtp_host = s.smtp_host;
  smtpForm.smtp_port = s.smtp_port;
  smtpForm.smtp_username = s.smtp_username;
  smtpForm.smtp_password = ""; // never populate the secret; blank = leave as-is
  smtpForm.smtp_from = s.smtp_from;
  smtpForm.smtp_use_tls = s.smtp_use_tls;
  voiceForm.voice_stun_urls = s.voice_stun_urls;
  voiceForm.voice_turn_url = s.voice_turn_url;
  voiceForm.voice_turn_realm = s.voice_turn_realm;
  voiceForm.voice_turn_secret = ""; // never populate the secret; blank = leave as-is
  brandForm.site_name = s.site_name;
  brandForm.brand_accent = s.brand_accent;
  brandForm.brand_secondary = s.brand_secondary;
}

async function loadSettings() {
  loadingSettings.value = true;
  error.value = "";
  try {
    const res = await adminApi.settings();
    settings.value = res.data;
    syncForms(res.data);
    await loadAuthProviders();
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingSettings.value = false;
  }
  // Deliberately after the block above and NOT awaited into it: measuring the
  // media root walks the filesystem, and the rest of this page should not wait
  // on it. Its own error state too — a storage figure that cannot be taken must
  // not present as "settings failed to load".
  void loadStorage();
  void loadDeadJobs();
  void loadSweeps();
}

const storage = ref<StorageUsage | null>(null);
const storageError = ref("");

/** How full the disk the media root sits on is, 0–1. */
const diskUsedFraction = computed(() => {
  const disk = storage.value?.disk;
  if (!disk || disk.total_bytes <= 0) return 0;
  return (disk.total_bytes - disk.free_bytes) / disk.total_bytes;
});

/** Disk usage as a whole percent, which is what the threshold is expressed in. */
const diskUsedPercent = computed(() => Math.round(diskUsedFraction.value * 100));

/** Whether the card should stop reporting and start warning — the rule itself
 *  is in utils/diskWarning.ts, where its edges are pinned. Guarded on there
 *  BEING a disk figure: an instance whose media root cannot be stat'd reports
 *  that on its own line rather than through a colour. */
const diskWarning = computed(
  () =>
    !!storage.value?.disk &&
    shouldWarn(diskUsedPercent.value, settings.value?.storage_warn_percent ?? DEFAULT_WARN_PERCENT),
);

const storageMeasuredAt = computed(() =>
  storage.value ? relativeTime(storage.value.measured_at) : "",
);

/**
 * What the two animation numbers actually come to.
 *
 * "480" and "40 megapixels" are not quantities anybody pictures. A size and a
 * duration are, so the card states them — and because the example has to pick an
 * aspect ratio to have a height at all, it picks 16:9, which is what the
 * overwhelming majority of screen recordings and reaction clips are.
 *
 * 20 fps rather than 24 or 30 for the same reason the budget exists: it is what
 * a GIF-shaped thing usually runs at, so the seconds figure is the one an
 * operator would actually observe.
 */
const animatedCeiling = computed(() => {
  const width = settings.value?.animated_max_width ?? 480;
  const budgetMp = settings.value?.animated_budget_mp ?? 40;
  const height = Math.max(1, Math.round((width * 9) / 16));
  const frames = Math.max(1, Math.floor((budgetMp * 1_000_000) / (width * height)));
  return { width, height, frames, seconds: Math.max(1, Math.round(frames / 20)) };
});

async function loadStorage() {
  storageError.value = "";
  try {
    const res = await adminApi.storage();
    storage.value = res.data;
  } catch (e) {
    storageError.value = apiMessage(e);
  }
}

// Background work that gave up. Distinct from every other list on this page in
// that an empty one is the good outcome — so it renders nothing at all when
// there is nothing wrong, rather than an empty-state inviting a search for a
// problem that isn't there.
const deadJobs = ref<DeadJob[]>([]);
const deadJobTotal = ref(0);
const deadJobsError = ref("");

async function loadDeadJobs() {
  deadJobsError.value = "";
  try {
    const res = await adminApi.deadJobs();
    deadJobs.value = res.data.items;
    deadJobTotal.value = res.data.total;
  } catch (e) {
    deadJobsError.value = apiMessage(e);
  }
}

// Recurring work, and whether it is still happening. Same empty-when-fine rule
// as the dead-job list above, and for the same reason — but the failure it
// reports is quieter: a sweep that stopped running raises nothing anywhere, so
// "healthy" here means "ran recently enough AND succeeded", not "no errors".
const sweeps = ref<SweepRun[]>([]);
const sweepsHealthy = ref(true);
const sweepsError = ref("");

/** Only the ones worth showing. A sweep that is fine is not evidence of
 *  anything and would dilute the two that are not. */
const sweepProblems = computed(() =>
  sweeps.value.filter((s) => s.ok === false || s.overdue),
);

async function loadSweeps() {
  sweepsError.value = "";
  try {
    const res = await adminApi.sweeps();
    sweeps.value = res.data.items;
    sweepsHealthy.value = res.data.healthy;
  } catch (e) {
    sweepsError.value = apiMessage(e);
  }
}

async function patchSettings(patch: SettingsPatch) {
  error.value = "";
  const res = await adminApi.updateSettings(patch);
  settings.value = res.data;
  // Nav/Register read the public config; refresh it so the change shows at once.
  await configStore.refresh();
  return res.data;
}

function setMode(mode: AdminSettings["registration_mode"]) {
  patchSettings({ registration_mode: mode }).catch((e) => (error.value = apiMessage(e)));
}

function setMembersCanInvite(value: boolean) {
  patchSettings({ members_can_invite: value }).catch((e) => (error.value = apiMessage(e)));
}

// ── Group review queue ───────────────────────────────────────────────────
const pendingGroups = ref<PendingGroup[]>([]);
const loadingPending = ref(false);
const reviewingId = ref<string | null>(null);
const rejectReasons = reactive<Record<string, string>>({});
const JOIN_POLICY_LABEL: Record<string, string> = {
  open: "anyone can join",
  request: "join by request",
  invite: "invite only",
};

async function loadPendingGroups() {
  loadingPending.value = true;
  try {
    const res = await groupsApi.pending();
    pendingGroups.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingPending.value = false;
  }
}

async function reviewGroup(g: PendingGroup, approve: boolean) {
  const reason = (rejectReasons[g.id] || "").trim();
  if (!approve && !reason) return;
  reviewingId.value = g.id;
  try {
    await groupsApi.review(g.id, approve, approve ? undefined : reason);
    pendingGroups.value = pendingGroups.value.filter((p) => p.id !== g.id);
    delete rejectReasons[g.id];
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    reviewingId.value = null;
  }
}

const GROUP_CREATION_OPTIONS = [
  {
    value: "approval" as const,
    label: "Members can propose, a reviewer approves",
    help: "New groups wait in the Groups tab until someone with the approve-groups capability says yes.",
  },
  {
    value: "open" as const,
    label: "Members can create groups freely",
    help: "No review. Fastest, but overlapping spaces accumulate.",
  },
  {
    value: "off" as const,
    label: "Only admins and reviewers",
    help: "The New group button is hidden from everyone else.",
  },
];

function setGroupMaxChannels(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ group_max_channels: n }).catch((e) => (error.value = apiMessage(e)));
}

function setNotificationRetention(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ notification_retention_days: n }).catch((e) => (error.value = apiMessage(e)));
}

function setStorageWarnPercent(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ storage_warn_percent: n }).catch((e) => (error.value = apiMessage(e)));
}

function setMediaOrphanDays(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ media_orphan_days: n }).catch((e) => (error.value = apiMessage(e)));
}

function setAnimatedMaxWidth(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ animated_max_width: n }).catch((e) => (error.value = apiMessage(e)));
}

function setAnimatedBudget(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ animated_budget_mp: n }).catch((e) => (error.value = apiMessage(e)));
}

function setWelcomeIntro(raw: string) {
  patchSettings({ welcome_intro: raw.trim() }).catch((e) => (error.value = apiMessage(e)));
}

function setAnimatedTimeout(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ animated_timeout_seconds: n }).catch((e) => (error.value = apiMessage(e)));
}

function setAttachmentMaxMb(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ attachment_max_mb: n })
    .then(() => configStore.refresh())
    .catch((e) => (error.value = apiMessage(e)));
}

// Refreshes the public config after saving: the composer refuses a file up
// front using these two, and it should start refusing by the new rule rather
// than the one it happened to load with.
function setAttachmentExtensions(raw: string) {
  patchSettings({ attachment_extensions: raw.trim() })
    .then(() => configStore.refresh())
    .catch((e) => (error.value = apiMessage(e)));
}

function setTrustedProxyHops(raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  patchSettings({ trusted_proxy_hops: n }).catch((e) => (error.value = apiMessage(e)));
}

function setGroupCreation(value: AdminSettings["group_creation"]) {
  patchSettings({ group_creation: value })
    .then(() => configStore.refresh())
    .catch((e) => (error.value = apiMessage(e)));
}

function setGoldStars(patch: SettingsPatch) {
  // patchSettings refreshes public config, which is where the star button and
  // chips read the switch — so they appear for the admin without a reload.
  patchSettings(patch).catch((e) => (error.value = apiMessage(e)));
}

function setGoldStarsPerWeek(raw: string) {
  // The server clamps to 1–21 rather than refusing.
  const value = Number.parseInt(raw, 10);
  if (Number.isNaN(value)) return;
  setGoldStars({ gold_stars_per_week: value });
}

function setSecurityHeader(patch: SettingsPatch) {
  patchSettings(patch).catch((e) => (error.value = apiMessage(e)));
}

function setVoiceEnabled(value: boolean) {
  patchSettings({ voice_enabled: value }).catch((e) => (error.value = apiMessage(e)));
}

function setCallFlag(key: "video_enabled" | "screenshare_enabled", value: boolean) {
  patchSettings({ [key]: value }).catch((e) => (error.value = apiMessage(e)));
}

function setCallCap(key: "video_max_participants" | "screenshare_max_viewers", raw: string) {
  // The server clamps rather than refuses — an operator typing 200 has
  // misunderstood what the number does, and the useful answer is the highest
  // value a peer-to-peer call actually survives.
  const value = Number.parseInt(raw, 10);
  if (Number.isNaN(value)) return;
  patchSettings({ [key]: value }).catch((e) => (error.value = apiMessage(e)));
}

async function saveVoiceIce() {
  savingVoice.value = true;
  try {
    // Only send the TURN secret when re-entered; blank leaves the stored one.
    const patch: SettingsPatch = {
      voice_stun_urls: voiceForm.voice_stun_urls.trim(),
      voice_turn_url: voiceForm.voice_turn_url.trim(),
      voice_turn_realm: voiceForm.voice_turn_realm.trim(),
    };
    if (voiceForm.voice_turn_secret.trim()) patch.voice_turn_secret = voiceForm.voice_turn_secret.trim();
    await patchSettings(patch);
    voiceForm.voice_turn_secret = ""; // clear the entry box; *_set reflects state
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    savingVoice.value = false;
  }
}

async function saveSmtp() {
  savingSmtp.value = true;
  try {
    const updated = await patchSettings({
      smtp_host: smtpForm.smtp_host.trim(),
      smtp_port: smtpForm.smtp_port || 587,
      smtp_username: smtpForm.smtp_username.trim(),
      smtp_from: smtpForm.smtp_from.trim(),
      smtp_use_tls: smtpForm.smtp_use_tls,
      // Only send the password when the admin actually typed one.
      ...(smtpForm.smtp_password ? { smtp_password: smtpForm.smtp_password } : {}),
    });
    syncForms(updated);
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    savingSmtp.value = false;
  }
}

async function saveBrand() {
  savingBrand.value = true;
  try {
    // patchSettings refreshes the public config, which App.vue watches → the new
    // colors apply live across the whole app (no reload). Blank = reset to default.
    const updated = await patchSettings({
      site_name: brandForm.site_name.trim(),
      brand_accent: brandForm.brand_accent.trim(),
      brand_secondary: brandForm.brand_secondary.trim(),
    });
    syncForms(updated);
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    savingBrand.value = false;
  }
}

// Colors only. The name is not a theme value with a shipped default to fall
// back to — resetting it would rename somebody's community as a side effect of
// asking for the default palette.
async function resetBrand() {
  brandForm.brand_accent = "";
  brandForm.brand_secondary = "";
  await saveBrand();
}

async function sendTest() {
  testing.value = true;
  testResult.value = "";
  try {
    const res = await adminApi.testEmail();
    testOk.value = true;
    testResult.value = `Sent to ${res.data.to}.`;
  } catch (e) {
    testOk.value = false;
    // Surface the SMTP failure detail when the server provides one.
    const detail =
      e instanceof ApiError && e.body && typeof e.body === "object" && "detail" in e.body
        ? String((e.body as { detail: unknown }).detail)
        : apiMessage(e);
    testResult.value = detail;
  } finally {
    testing.value = false;
  }
}

// ── auth providers (OIDC SSO) ──
const DEFAULT_SCOPES = "openid email profile";
// Presets prefill the add-form; the backend stays fully generic (issuer-driven).
// Patreon is a plain-OAuth2 adapter on the server: its endpoints are fixed there,
// so the preset carries a kind and its scopes instead of an issuer.
const PROVIDER_PRESETS: Record<string, { kind: string; slug: string; display_name: string; issuer: string; scopes: string }> = {
  google: { kind: "oidc", slug: "google", display_name: "Google", issuer: "https://accounts.google.com", scopes: DEFAULT_SCOPES },
  patreon: { kind: "patreon", slug: "patreon", display_name: "Patreon", issuer: "", scopes: "identity identity[email]" },
  generic: { kind: "oidc", slug: "", display_name: "", issuer: "", scopes: DEFAULT_SCOPES },
};

function callbackUrl(slug: string): string {
  // Each provider needs this exact redirect URI registered in its console.
  return `${window.location.origin}/api/auth/oidc/${slug || "<slug>"}/callback`;
}

function applyPreset(key: "google" | "patreon" | "generic") {
  const preset = PROVIDER_PRESETS[key];
  newProvider.kind = preset.kind;
  newProvider.slug = preset.slug;
  newProvider.display_name = preset.display_name;
  newProvider.issuer = preset.issuer;
  newProvider.scopes = preset.scopes;
}

async function loadAuthProviders() {
  const res = await adminApi.authProviders();
  authProviders.value = res.data.items;
  // Reset the per-row secret entry boxes to blank on (re)load.
  for (const k of Object.keys(providerSecretEntry)) delete providerSecretEntry[k];
}

async function createProvider() {
  creatingProvider.value = true;
  providerError.value = "";
  try {
    await adminApi.createAuthProvider({
      kind: newProvider.kind,
      slug: newProvider.slug.trim().toLowerCase(),
      display_name: newProvider.display_name.trim(),
      issuer: newProvider.issuer.trim(),
      client_id: newProvider.client_id.trim(),
      scopes: newProvider.scopes.trim() || DEFAULT_SCOPES,
      ...(newProvider.client_secret ? { client_secret: newProvider.client_secret } : {}),
    });
    newProvider.kind = "oidc";
    newProvider.slug = "";
    newProvider.display_name = "";
    newProvider.issuer = "";
    newProvider.client_id = "";
    newProvider.client_secret = "";
    newProvider.scopes = DEFAULT_SCOPES;
    await loadAuthProviders();
    await configStore.refresh();
  } catch (e) {
    providerError.value = apiMessage(e);
  } finally {
    creatingProvider.value = false;
  }
}

async function saveProvider(p: AuthProvider) {
  providerBusy.value = p.id;
  error.value = "";
  try {
    const secret = providerSecretEntry[p.id];
    await adminApi.updateAuthProvider(p.id, {
      display_name: p.display_name.trim(),
      issuer: p.issuer.trim(),
      client_id: p.client_id.trim(),
      scopes: p.scopes.trim() || DEFAULT_SCOPES,
      ...(secret ? { client_secret: secret } : {}),
    });
    await loadAuthProviders();
    await configStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    providerBusy.value = null;
  }
}

async function toggleProvider(p: AuthProvider, enabled: boolean) {
  error.value = "";
  try {
    await adminApi.updateAuthProvider(p.id, { enabled });
    p.enabled = enabled;
    await configStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
    await loadAuthProviders(); // resync the checkbox to server truth on failure
  }
}

async function deleteProvider(p: AuthProvider) {
  if (
    !window.confirm(
      `Delete the “${p.display_name}” login provider? Members who linked it will fall back to password login.`,
    )
  )
    return;
  error.value = "";
  try {
    await adminApi.deleteAuthProvider(p.id);
    await loadAuthProviders();
    await configStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// ── rules ──
const rules = ref<Rule[]>([]);
const loadingRules = ref(false);
const newRuleTitle = ref("");
const newRuleBody = ref("");
const newRuleHighlighted = ref(false);
const creatingRule = ref(false);

async function loadRules() {
  loadingRules.value = true;
  error.value = "";
  try {
    const res = await adminApi.rules();
    rules.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingRules.value = false;
  }
}

async function createRule() {
  if (!newRuleTitle.value.trim()) return;
  creatingRule.value = true;
  error.value = "";
  try {
    const res = await adminApi.createRule(
      newRuleTitle.value.trim(),
      newRuleBody.value.trim(),
      newRuleHighlighted.value,
    );
    rules.value.push(res.data);
    newRuleTitle.value = "";
    newRuleBody.value = "";
    newRuleHighlighted.value = false;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    creatingRule.value = false;
  }
}

async function saveRule(r: Rule) {
  if (!r.title.trim()) return;
  try {
    const res = await adminApi.updateRule(r.id, { title: r.title.trim(), body: r.body ?? "" });
    const i = rules.value.findIndex((x) => x.id === res.data.id);
    if (i !== -1) rules.value[i] = res.data;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function toggleHighlight(r: Rule, on: boolean) {
  try {
    const res = await adminApi.updateRule(r.id, { highlighted: on });
    const i = rules.value.findIndex((x) => x.id === res.data.id);
    if (i !== -1) rules.value[i] = res.data;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// Reorder by swapping the moved rule's position with its neighbour (same shape
// as moveBoard) — UI-created rules have distinct monotonic positions.
async function moveRule(r: Rule, dir: -1 | 1) {
  const i = rules.value.findIndex((x) => x.id === r.id);
  const j = i + dir;
  if (j < 0 || j >= rules.value.length) return;
  const other = rules.value[j];
  const pa = r.position;
  const pb = other.position;
  try {
    await adminApi.updateRule(r.id, { position: pb });
    await adminApi.updateRule(other.id, { position: pa });
    r.position = pb;
    other.position = pa;
    rules.value.splice(i, 1);
    rules.value.splice(j, 0, r);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function deleteRule(r: Rule) {
  if (!confirm(`Delete rule "${r.title}"?`)) return;
  try {
    await adminApi.deleteRule(r.id);
    rules.value = rules.value.filter((x) => x.id !== r.id);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// ── emoji ──
async function loadEmojis() {
  try {
    const res = await emojiApi.list();
    emojis.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

function onEmojiFile(ev: Event) {
  const file = (ev.target as HTMLInputElement).files?.[0] ?? null;
  emojiFile.value = file;
  if (emojiPreview.value) URL.revokeObjectURL(emojiPreview.value);
  emojiPreview.value = file ? URL.createObjectURL(file) : null;
}

function openEmojiDialog() {
  emojiError.value = "";
  emojiDialogOpen.value = true;
}

/** Also the reset. A dialog that reopens holding the last attempt's half-typed
 *  shortcode is a dialog that will eventually publish one. */
function closeEmojiDialog() {
  emojiDialogOpen.value = false;
  newEmojiCode.value = "";
  newEmojiName.value = "";
  emojiFile.value = null;
  if (emojiPreview.value) URL.revokeObjectURL(emojiPreview.value);
  emojiPreview.value = null;
  if (emojiFileInput.value) emojiFileInput.value.value = "";
}

async function uploadEmoji() {
  if (!newEmojiCode.value.trim() || !emojiFile.value) return;
  uploadingEmoji.value = true;
  emojiError.value = "";
  try {
    const created = await emojiApi.create(
      newEmojiCode.value.trim().toLowerCase(),
      emojiFile.value,
      newEmojiName.value.trim() || undefined,
    );
    emojis.value.push(created);
    emojis.value.sort((a, b) => a.shortcode.localeCompare(b.shortcode));
    closeEmojiDialog();
    await emojiStore.refresh(); // light up the new emoji app-wide
  } catch (e) {
    // Stays in the dialog, beside the field that has to change. The server
    // refuses a duplicate shortcode with 409 `shortcode_taken`, which is the
    // one failure somebody can actually act on.
    emojiError.value =
      errorCode(e) === "shortcode_taken"
        ? `:${newEmojiCode.value.trim().toLowerCase()}: is already taken.`
        : apiMessage(e);
  } finally {
    uploadingEmoji.value = false;
  }
}

async function deleteEmoji(e: CustomEmoji) {
  if (!confirm(`Delete :${e.shortcode}:? Existing reactions using it will show its shortcode.`)) return;
  try {
    await emojiApi.remove(e.id);
    emojis.value = emojis.value.filter((x) => x.id !== e.id);
    await emojiStore.refresh();
  } catch (err) {
    error.value = apiMessage(err);
  }
}

// ── roles ──
async function loadRoles() {
  try {
    const res = await roleApi.list();
    roles.value = res.data.items;
    capabilityList.value = res.data.capabilities;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

function replaceRole(updated: Role) {
  const i = roles.value.findIndex((x) => x.id === updated.id);
  if (i !== -1) roles.value[i] = updated;
}

// ── engagement tuning ──
const engagement = ref<EngagementConfig | null>(null);
const engLevels = ref(""); // level_thresholds as a comma-separated string
const savingEng = ref(false);
const engSaved = ref(false);
const engGroups = [
  {
    title: "Resonance & standing",
    hint: "How engagement on posts and chat turns into resonance, pulse and levels.",
    fields: [
      { key: "hot_halflife_days", label: "Hot half-life (days)", step: 1 },
      { key: "member_halflife_days", label: "Member pulse half-life (days)", step: 1 },
      { key: "weight_reaction", label: "Reaction weight", step: 0.5 },
      { key: "weight_reply", label: "Reply weight", step: 0.5 },
      { key: "given_credit", label: "Engagement-given credit", step: 0.05 },
      { key: "engager_factor_min", label: "Engager factor — min", step: 0.1 },
      { key: "engager_factor_max", label: "Engager factor — max", step: 0.1 },
      { key: "hot_taste_min", label: "Taste-eligible hotness", step: 1 },
      { key: "early_engager_limit", label: "Early engagers credited", step: 1 },
      { key: "taste_threshold", label: "Taste-maker points", step: 1 },
      { key: "chat_chars_per_point", label: "Chat characters per standing point", step: 10 },
      { key: "level_growth", label: "Level growth past the curve (×)", step: 0.05 },
      { key: "recompute_interval_minutes", label: "Recompute interval (min)", step: 5 },
      // How long a closed poll's answer stays pinned to its channel before
      // the pin lapses on its own.
      { key: "poll_results_window_hours", label: "Poll result stays pinned (hrs)", step: 1 },
    ],
  },
  {
    title: "Chat bursts",
    hint:
      "Which stretches of conversation the engine treats as worth surfacing. The half-life is in hours, not days — chat goes stale overnight.",
    fields: [
      { key: "burst_halflife_hours", label: "Burst half-life (hours)", step: 1 },
      { key: "burst_min_liveliness", label: "Minimum liveliness to record", step: 1 },
      { key: "burst_window_days", label: "Detection window (days)", step: 1 },
      { key: "nominate_min_liveliness", label: "Minimum to nominate in-room", step: 1 },
    ],
  },
  {
    title: "Stream ordering",
    hint:
      "Resonance nudges a thread forward in the stream rather than into a separate spotlight — it changes order, never what's shown. Set the cap to 0 for a purely chronological stream.",
    fields: [
      { key: "feed_boost_hours_per_point", label: "Hours gained per resonance point", step: 0.5 },
      { key: "feed_boost_max_hours", label: "Most a thread can gain (hours)", step: 1 },
    ],
  },
  {
    title: "Highlights",
    hint:
      "When a moderator or a group's owner vouches for a post, it joins the catch-up view for the people that post already reaches. Highlights come down on their own so nobody has to remember to clear them, and the cap keeps the surface short enough to be worth opening.",
    fields: [
      { key: "highlight_lifetime_days", label: "How long a highlight lasts (days)", step: 1 },
      { key: "highlight_max_active", label: "Most highlights up at once", step: 1 },
    ],
  },
  {
    title: "Who has gone quiet",
    hint:
      "What the Insights tab counts as drifting. It reports absence only — who has not been seen, and for how long — and never ranks anyone by what they contribute. Members are told the community's admins can see when they were last here.",
    fields: [
      { key: "quiet_after_days", label: "Days away before it is worth saying (days)", step: 1 },
      { key: "streak_worth_noting", label: "Streak that counts as a habit (days)", step: 1 },
    ],
  },
  {
    title: "What you missed",
    hint:
      "How the catch-up list is ordered. Present-anyway weight is a multiplier for conversations you were already in — 0 hides them entirely, 1 ignores whether you were there.",
    fields: [
      { key: "missed_floor", label: "Present-anyway weight (0–1)", step: 0.05 },
      { key: "rank_weight_hot", label: "Resonance weight", step: 0.1 },
      { key: "rank_weight_liveliness", label: "Liveliness weight", step: 0.1 },
      { key: "rank_weight_room_affinity", label: "Channel-affinity tilt", step: 0.1 },
      { key: "rank_weight_tag_affinity", label: "Label-affinity tilt", step: 0.1 },
    ],
  },
  {
    title: "Conversation windowing",
    hint:
      "Where one conversation ends and the next begins — used by both promotion ranges and burst detection. The gap is relative to each channel's own tempo, clamped by the floor and ceiling below.",
    fields: [
      { key: "session_min_gap_minutes", label: "Shortest gap that can split (min)", step: 1 },
      { key: "session_max_gap_hours", label: "Longest gap before a split (hours)", step: 1 },
      { key: "session_gap_tempo_multiple", label: "Gap × channel tempo", step: 0.5 },
      { key: "session_weight_participant", label: "Liveliness — per participant", step: 0.5 },
      { key: "session_weight_reply_link", label: "Liveliness — per reply", step: 0.5 },
      { key: "session_weight_reaction", label: "Liveliness — per reaction", step: 0.5 },
      { key: "session_weight_message", label: "Liveliness — per message", step: 0.05 },
      { key: "anchor_weight_reply", label: "Anchor — per reply", step: 0.5 },
      { key: "anchor_weight_distinct_replier", label: "Anchor — per distinct replier", step: 0.5 },
      { key: "anchor_weight_reaction", label: "Anchor — per reaction", step: 0.5 },
    ],
  },
] as const;

async function loadEngagement() {
  try {
    const res = await adminApi.engagement();
    engagement.value = res.data;
    engLevels.value = res.data.level_thresholds.join(", ");
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function saveEngagement() {
  if (!engagement.value) return;
  savingEng.value = true;
  error.value = "";
  engSaved.value = false;
  try {
    const levels = engLevels.value
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n));
    const res = await adminApi.updateEngagement({ ...engagement.value, level_thresholds: levels });
    engagement.value = res.data;
    engLevels.value = res.data.level_thresholds.join(", ");
    engSaved.value = true;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    savingEng.value = false;
  }
}

// ── badges ──
const badges = ref<AdminBadge[]>([]);
const creatingBadge = ref(false);
const newBadge = reactive({ name: "", description: "", icon: "🏅", color: "#4A5D7E" });

async function loadBadges() {
  try {
    const res = await adminApi.badges();
    badges.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function createBadge() {
  if (!newBadge.name.trim()) return;
  creatingBadge.value = true;
  error.value = "";
  try {
    const res = await adminApi.createBadge({
      name: newBadge.name.trim(),
      description: newBadge.description.trim(),
      icon: newBadge.icon.trim() || "🏅",
      color: newBadge.color,
    });
    badges.value.push({ ...res.data, awarded_count: 0, holder_ids: [] });
    newBadge.name = "";
    newBadge.description = "";
    newBadge.icon = "🏅";
    newBadge.color = "#4A5D7E";
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    creatingBadge.value = false;
  }
}

async function saveBadge(b: AdminBadge) {
  try {
    await adminApi.updateBadge(b.id, { name: b.name, description: b.description, icon: b.icon, color: b.color });
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function deleteBadge(b: AdminBadge) {
  if (!window.confirm(`Delete the “${b.name}” badge? Members holding it will lose it.`)) return;
  try {
    await adminApi.deleteBadge(b.id);
    badges.value = badges.value.filter((x) => x.id !== b.id);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

function badgeHolders(b: AdminBadge): Author[] {
  return b.holder_ids
    .map((id) => directory.value.find((u) => u.id === id))
    .filter((u): u is Author => !!u);
}

function nonHolders(b: AdminBadge): Author[] {
  const held = new Set(b.holder_ids);
  return directory.value.filter((u) => !held.has(u.id));
}

async function awardBadge(b: AdminBadge, uid: string) {
  try {
    await adminApi.awardBadge(b.id, uid);
    if (!b.holder_ids.includes(uid)) {
      b.holder_ids.push(uid);
      b.awarded_count += 1;
    }
  } catch (err) {
    error.value = apiMessage(err);
  }
}

async function revokeBadge(b: AdminBadge, uid: string) {
  try {
    await adminApi.revokeBadge(b.id, uid);
    b.holder_ids = b.holder_ids.filter((x) => x !== uid);
    b.awarded_count = Math.max(0, b.awarded_count - 1);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

function nonRoleMembers(r: Role): Author[] {
  const ids = new Set(r.members.map((m) => m.id));
  return directory.value.filter((u) => !ids.has(u.id));
}

async function createRole() {
  if (!newRoleName.value.trim()) return;
  creatingRole.value = true;
  error.value = "";
  try {
    const res = await roleApi.create(newRoleName.value.trim(), newRoleColor.value);
    roles.value.unshift(res.data);
    newRoleName.value = "";
    newRoleColor.value = "#4A5D7E";
    await rolesStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    creatingRole.value = false;
  }
}

async function saveRole(r: Role) {
  if (!r.name.trim()) return;
  try {
    const res = await roleApi.update(r.id, { name: r.name.trim(), color: r.color });
    replaceRole(res.data);
    await rolesStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function toggleCap(r: Role, cap: string, on: boolean) {
  const next = on ? [...new Set([...r.capabilities, cap])] : r.capabilities.filter((c) => c !== cap);
  try {
    const res = await roleApi.update(r.id, { capabilities: next });
    replaceRole(res.data);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function toggleMentionable(r: Role, on: boolean) {
  try {
    replaceRole((await roleApi.update(r.id, { mentionable: on })).data);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function deleteRole(r: Role) {
  if (!confirm(`Delete role "${r.name}"? Members lose it (and any capabilities it granted).`)) return;
  try {
    await roleApi.remove(r.id);
    roles.value = roles.value.filter((x) => x.id !== r.id);
    await rolesStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function addRoleMember(r: Role, userId: string) {
  try {
    const res = await roleApi.addMember(r.id, userId);
    replaceRole(res.data);
    await rolesStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function removeRoleMember(r: Role, userId: string) {
  try {
    const res = await roleApi.removeMember(r.id, userId);
    replaceRole(res.data);
    await rolesStore.refresh();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function loadDirectory() {
  try {
    const res = await usersApi.directory();
    directory.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// ── reports ──
const reports = ref<AdminReport[]>([]);
const loadingReports = ref(false);
const reportStatus = ref<"open" | "resolved" | "dismissed">("open");
const TARGET_LABELS: Record<string, string> = {
  post: "Post",
  message: "Chat message",
};

async function loadReports() {
  loadingReports.value = true;
  error.value = "";
  try {
    const res = await adminApi.reports(reportStatus.value);
    reports.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingReports.value = false;
  }
}

async function setReportStatus(r: AdminReport, status: "open" | "resolved" | "dismissed") {
  try {
    await adminApi.resolveReport(r.id, status);
    await loadReports();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function removeReported(r: AdminReport) {
  if (!confirm("Permanently remove this content for everyone?")) return;
  try {
    if (r.target_type === "post") await adminApi.deletePost(r.target_id);
    else if (r.target_type === "message") await adminApi.deleteMessage(r.target_id);
    r.target = null;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function restoreReported(r: AdminReport) {
  try {
    await historyApi.restore(r.target_type, r.target_id);
    if (r.target) r.target.removed = false;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// ── appeals ──
const appeals = ref<AdminAppeal[]>([]);
const loadingAppeals = ref(false);

async function loadAppeals() {
  loadingAppeals.value = true;
  error.value = "";
  try {
    const res = await adminApi.appeals("open");
    appeals.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingAppeals.value = false;
  }
}

async function reinstateFromAppeal(a: AdminAppeal) {
  try {
    await adminApi.unsuspend(a.user_id); // also resolves the user's open appeals
    await loadAppeals();
  } catch (e) {
    error.value = apiMessage(e);
  }
}

async function dismissAppeal(a: AdminAppeal) {
  try {
    await adminApi.resolveAppeal(a.id);
    appeals.value = appeals.value.filter((x) => x.id !== a.id);
  } catch (e) {
    error.value = apiMessage(e);
  }
}

// ── handle-change requests ──
const handleReqs = ref<HandleChangeRequest[]>([]);
const loadingHandles = ref(false);
const handleBusy = ref<string | null>(null);
// Per-row optional rejection reason, keyed by request id.
const rejectNotes = reactive<Record<string, string>>({});

async function loadHandleRequests() {
  loadingHandles.value = true;
  error.value = "";
  try {
    const res = await adminApi.handleRequests("pending");
    handleReqs.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loadingHandles.value = false;
  }
}

async function approveHandle(r: HandleChangeRequest) {
  handleBusy.value = r.id;
  error.value = "";
  try {
    await adminApi.approveHandleRequest(r.id);
    handleReqs.value = handleReqs.value.filter((x) => x.id !== r.id);
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    handleBusy.value = null;
  }
}

async function rejectHandle(r: HandleChangeRequest) {
  handleBusy.value = r.id;
  error.value = "";
  try {
    await adminApi.rejectHandleRequest(r.id, (rejectNotes[r.id] ?? "").trim() || undefined);
    handleReqs.value = handleReqs.value.filter((x) => x.id !== r.id);
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    handleBusy.value = null;
  }
}

onMounted(async () => {
  // Member pickers (rooms/roles) read the public directory, so a delegated
  // manager can assign members without the super-admin user list.
  await loadDirectory();
  // Load only what the caller can see; sensitive lists (users/roles/settings)
  // are super-admin only.
  if (isSuperAdmin.value) {
    await loadUsers();
    await loadRoles();
    await loadBadges();
    await loadEngagement();
    await loadSettings();
  }
  // Rooms load themselves — AdminRooms owns that tab entirely now.
  if (isSuperAdmin.value || session.can("manage_rules")) await loadRules();
  if (isSuperAdmin.value || session.can("manage_emoji")) await loadEmojis();
  if (isSuperAdmin.value || session.can("moderate_content")) await loadReports();
  if (isSuperAdmin.value || session.can("moderate_users")) await loadAppeals();
  if (isSuperAdmin.value || session.can("moderate_users")) await loadHandleRequests();
  if (isSuperAdmin.value || session.can("approve_groups")) await loadPendingGroups();
  // Deep-link from a report notification (/admin?tab=reports).
  const wanted = String(route.query.tab ?? "") as Tab;
  if ((tabs as readonly string[]).includes(wanted) && visibleTabs.value.includes(wanted)) {
    tab.value = wanted;
  }
  // Land on the first tab the caller can actually use.
  if (!visibleTabs.value.includes(tab.value)) tab.value = visibleTabs.value[0] ?? "settings";
});

// Leaving the page with the dialog open would strand the preview's blob —
// closing the tab collects it, but navigating within the app does not.
onBeforeUnmount(() => {
  if (emojiPreview.value) URL.revokeObjectURL(emojiPreview.value);
});
</script>
