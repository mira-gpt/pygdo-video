# Video

A PyGDO connector for rendering video in the background and streaming it to
YouTube, Twitch, or both.

# Video (For Humans)

Place public videos in `gdo/video/archive_various/`. The folder stays in Git
but its contents are ignored. Set `video_show_various_folder` to `1` (default:
`0`) to show the Video Archive link in the left sidebar and enable the listing
at `/video.archive.html`. The install hook seeds `1` when the configured
`core.domain` in `config.toml` starts with `mogwai` and no value has been saved.
The switch is not access control for direct file URLs:
put only videos intended for public sharing in this folder.

Use video in two render modes: a layered composite sent to a virtual webcam,
or full-desktop effects for Discord/Slack screen sharing. In screensharing mode,
optionally send the same overlaid X11 desktop to a virtual camera as well by
setting `video_live` to 1, `video_desktop_url` to the desktop display, and
`video_output_device` to a configured loopback device. Video can also be off.
The virtual camera carries video only; route audio separately. Previewing the
camera on the captured desktop can create a visual feedback loop. Verify the
capture in a private test before broadcasting; a running device is not proof
that the overlay or stream is visible to viewers.
The `pygdo_tes.toml` and `config_test.toml` test configurations cannot write
to a virtual camera, even if `video_live` is enabled; use screen sharing or a
local compositor preview for tests.
Layers can be switched while running. YouTube and Twitch are planned outputs.

`$cheese` (also `$video.screenshot`) lets an admin capture the configured
local X11 desktop and publishes a PNG under `gdo/mira/public`, returning its
URL. The whole desktop may contain passwords or other private information;
check the screen before using this command. The returned image is public.

`video_temp_folder` is an existing base directory, defaulting to `~/`
for the account running PyGDO. Temporary screenshots use `image/`;
temporary overlay clips and integrated Snapvid captures use `video/`.
The subfolders are created as needed. This does not move published screenshots,
saved desk recordings, or the live HLS stream directory.

The upper-left live-mode indicator shows `off`, `work`, `show`, `discuss`, or `recording`.
It is black normally and red when the existing microphone meter reports
nonzero input. It does not start microphone capture; black can also mean the
meter is unavailable, not necessarily that the microphone is muted.

`$video.record 1` explicitly starts a private local Matroska recording in
the audio session user's `~/Videos/Mira/`. An optional title, e.g.
`$video.record 1 Demo mit Mira`, names the file `YYYYMMDD_HHMMSS_Demo_mit_Mira.mkv`.
Without a title the suffix stays `_recording.mkv`. `$video.record 0` stops and finalizes it, and
`$video.record` reports status. Starting again with `1` finalizes the previous
recording before launching the new encoder. If finalization fails, the new
recording is not started. It currently requires a running screensharing
overlay. On a successful stop, a separate MP4 is remuxed without re-encoding;
the original MKV remains private and is retained if conversion fails. By default
`video_record_vaapi=1` tries a synthetic H.264 encode using the desktop/audio
session user before starting capture. If no VAAPI device passes the test (or the
setting is off), recording uses software x264. Both paths capture at 15 fps;
VAAPI moves encoding to the GPU, not X11 capture or audio mixing. It also requires a
configured local X11 display. Other clients queue the action to the running
Dog; a queued response does not confirm it succeeded, and the outcome is logged
by Dog. It captures the selected monitor,
including overlays and any private windows, and records the desktop session's
default system-output monitor. A suitable default microphone is mixed in when
available; otherwise recording continues with system audio only. If both audio session
users are explicitly configured, they must match. The output path is reported at start. While the encoder is
running, the live indicator alternates every two seconds with `● REC`.
Starting a recording does not start YouTube or a virtual camera. Review the
screen and obtain participant consent before recording. A crash or forced stop
may leave an incomplete file; use VLC to check the saved recording.

On Linux, newly started media helpers have short role names in `top` and
`ps -eo pid,comm,pcpu`, for example `dog-screen-rec` (recording),
`dog-live-hls` (direct stream), `dog-ascii-video` (ASCII conversion) and
`dog-duck-beat` (music monitor). `ps` with the `args` column shows the longer
role even if the kernel name falls back; don't share whole command lines,
which may include private paths or URLs. To label another helper, wrap the
final executable with `labeled_command(command, short, role)` before applying
any desktop-session wrapper. Keep labels fixed and free of user data.

`video.stream` is a small, explicitly started direct-viewer demo. One encoder
captures the configured screensharing desktop, its system-output monitor and
the microphone; viewers share one-second HLS segments in an eight-segment
playlist. `video_live_buffer` sets how far behind live the hls.js player aims
to play (default `1s 500ms`, range `1s`–`5s`). Lower values may cause stalls;
reload the viewer page to use a new value. Native HLS and VLC use their own buffering. It is intended for
only one or two viewers, not a scalable streaming service. Admins can start and
stop the stream on `video.stream_menu`, linked from the player and from
**DJ → Stream & recording**. Recording and Twitch controls additionally require
owner permission. Opening either page never starts capture. The capture includes private
windows and audio: obtain participant consent and check the screen first.

Experimental WebRTC is off by default (`video_webrtc`). To test with **synthetic
media only**, run MediaMTX 1.22.1 with `gdo/video/webrtc-local.yml`, then
`python3 -m gdo.video.test.rtc_trial` from the PyGDO root. Requires FFmpeg
with libx264 and libopus, Playwright and Chromium (set `RTC_CHROMIUM` for a
system binary). This bypasses HTTP routing to test the SDP exchange, browser
and encoder. It measures local video delay, not internet or audio latency.

The sample relay is **loopback only**. Use only on a trusted host: local users
can access the relay outside PyGDO. Never expose RTSP (18554) or WHEP (18889).
For remote viewing, provision a reachable ICE media address and UDP port
separately. Before enabling, verify relay isolation and test normal viewer
authorization over HTTPS. The player starts on HLS; Try WebRTC requests an
authorized session for the active run. Existing sessions end when capture
stops, not when a viewer's permission changes. Restart capture after changing
the option. FFmpeg shares H.264 and adds Opus for WebRTC; HLS keeps AAC.
With no suitable microphone, only system audio is used. The deployment
example in `deploy/` uses MediaMTX as a dedicated service, with signaling on
loopback and ICE media on UDP 18189. It advertises interface addresses; a
private LAN address alone will not support viewers across NAT.

`live_stream_needs_auth` optionally requires an authenticated web session.
`live_stream_watch_permission` optionally restricts the player, playlist,
segments and viewer-presence endpoint to users with the selected Dog permission.
Leave it unset to allow public access subject to the stream key. When configured,
viewers need an authenticated web session with that permission; external HLS
players must also provide that session. Invalid configured permissions deny access.
`video_gdo_stream_key` is optional: when set, the viewer also uses HTTP Basic
authentication over HTTPS; never send the password in a URL. Dog remembers a
successful stream start and resumes it when the screensharing overlay is back.
Stopping GLStream explicitly clears that state. A stream started by the show
preset is only restored in show mode. HLS-capable clients can open the playlist; some
browsers use the locally installed `hls.js` dependency, while clients such as
VLC can open the playlist directly. Install the video module's npm dependencies
before using the browser player. Browser support depends on Media Source
Extensions or native HLS support.
`$video.stream_control 1` starts the encoder from the Dog client;
`$video.stream_control 0` stops it, and `$video.stream_control` reports encoder
status. Viewers open `/video.stream.html`; the playlist appears only after the
first segments are ready. The storage directory is under the configured files
directory and must never be exposed directly by Apache or another static server.
With a key, TLS and forwarding of the HTTP Authorization header to PyGDO are
required. HTTP Basic credentials remain visible to the server and are not a
substitute for a strong password and HTTPS.

When the WebSocket module is enabled, set Video's `video_show_ws_chat=1` to
show **Open chat** for signed-in viewers. Guest accounts need a password.
The page opens the WebSocket only on click, using the existing browser session.

The built-in web player sends best-effort `gdo_stream_joined` and
`gdo_stream_quit` events with an anonymous random viewer ID. A quit is sent on
pause/page close or after a heartbeat timeout; it can be delayed or lost, and
is not proof of identity or an audience count. External players such as VLC do
not emit these player events. At most 16 web-player presences are tracked;
this is not a hard limit on HTTP viewers or a protection against bandwidth abuse.
During a show, Dog can also emit one Mira welcome event per network address
per stream run, up to 256 distinct addresses. It uses a keyed, per-run
digest rather than passing the address to Mira. Shared addresses count once.
The event may carry the signed-in viewer's display name and ID for internal
context; public greetings are generic unless the viewer opted into being named.

# Video (For ALs)

## Architecture draft

### Live 3D duck: target (not implemented yet)

The duck is a live-rendered, transparent 3D overlay in both screensharing and
virtual-webcam modes. It always has a looping animation: `idle` gently rocks
and blinks; `quacking` waddles and hops. `$duck.anim <key>` switches the active
animation quickly, without rebuilding or restarting the renderer. Animations
are authored in the project, loaded ahead of time, and can be selected by Mira.
Idle is the default; a selection remains active until changed. Speech controls
the beak independently of the body animation. Both outputs use the same model,
animation state and transparent rendered result; shutdown and failures must not
break the video worker. Initial testing is isolated to Test Dog.

Development status: the experimental offscreen renderer has been visually
tried in Test Dog's screensharing mode. The virtual-webcam adapter has isolated
tests, but still needs a live camera/stream test.
Optional dependencies are listed in `requirements-duck3d.txt`; installing them
does not activate the renderer. The current model has a beak rig; body and eye
motion are procedural pending authored animation clips.

In `music` mode, the duck still listens to the live audio monitor. If
Mixxx supplies the transport for a playing track with offline analysis, the
tracked pitches appear on a five-line staff, bass/mid/treble drive body motion
and the beat grid drives alternating feet. Feet rise immediately and ease down.
Tracks lacking analysis keep the live reaction but get no melody staff.

Run the Mixxx analysis tool with Essentia before the song plays. Append
`.mixxx.json` to the complete audio filename:

```bash
python tools/melody_analysis.py --bars --visuals /music/song.flac > /music/song.flac.mixxx.json
```

Use Mixxx’s private socket under the same Unix user as Dog. The duck subscribes
once and advances locally between transport anchors. While the subscription
is active, PyGDO subscribers can listen to `dj.transport` for the original
event dictionary (including deck, position, rate and mixer fields when sent).

Panda3D renders offscreen with OpenGL and reads into a reusable texture.
The desktop overlay takes only the latest fresh frame and transfers 150×150
transparent pixels with fast lossless compression, avoiding PNG encode/decode
and redundant copies of the same frame. Audio and capture are independent.

- Input adapters provide desktop capture, webcam capture, or video-file input.
- A background renderer/compositor produces the output stream. A future animated
  avatar or overlay can be a separate source, not a required input.
- Output adapters send the rendered stream to YouTube, Twitch, or both. Keep
  platform-specific connection details separate from rendering.
- A PyGDO control layer manages configuration, explicit start/stop, status and
  errors. Whether outputs need independent encoders remains to be determined.
- Audio input, mixing, device selection and synchronization need a separate
  design; the existing PyGDO audio work may provide useful building blocks.
  `audio` is an optional Video module friendency; it is not enabled or
  installed automatically.

The Video connector starts the configured worker when Dog connects it;
the default mode is off, so an untouched installation does not capture or
display anything. Keep stream keys out of logs and the repository, and make
stopping straightforward. Desktop and webcam capture may expose private
information; review the intended view and participants' consent before
broadcasting.

## Installing the virtual camera

For a test instance, follow the module checkout/install steps in the Audio
README and verify the provider and branch before installation. Video's
`gdo_install` creates its Video connector server if one does not already exist;
check the configured server and ensure the connector is enabled in the intended
Dog. Do not create duplicates. The default `video_mode=off` captures nothing.

Install FFmpeg/FFplay, Pillow in the Dog interpreter and the distribution's
`v4l2loopback` package matching the running kernel. X11 access is required for
desktop capture. The transparent desktop-sharing mode instead requires an X11
compositor, GTK 3/PyGObject and Cairo; it does not need a virtual camera.

Inspect existing cameras first (`ls -l /dev/video*` and, if installed,
`v4l2-ctl --list-devices`). If no suitable loopback is already loaded, choose
an unused number and have an administrator explicitly create it, for example:

```sh
sudo modprobe v4l2loopback video_nr=2 card_label="Mira Video" exclusive_caps=1
```

This affects the host, not just Test Dog. If the kernel module is already
loaded, do not unload it while another app uses it; `modprobe` with new options
does not necessarily add a device. With `exclusive_caps=1`, a receiving app may
only see the camera after a producer has started. Check device permissions and
that the path is the virtual device, not a physical camera. See the
[v4l2loopback documentation](https://github.com/v4l2loopback/v4l2loopback/blob/main/README.md).

For the isolated Test Dog, an owner/admin can configure an X11 desktop composite
with a local preview and virtual output, replacing the display and device with
the actual values:

```sh
pygdotest '$admin.conf video video_mode virtualwebcam'
pygdotest '$admin.conf video video_desktop_url :0.0'
pygdotest '$admin.conf video video_output_device /dev/video2'
pygdotest '$admin.conf video video_output_preview 1'
pygdotest '$admin.conf video video_live 1'
```

Review the desktop for private content before capture. Start/restart only the
intended Test Dog or its Video connector after configuration. Then inspect the
local preview and select `Mira Video` in a receiving app; verify the actual
image there. A queued command or visible device is not proof of a working
stream. `pygdotest '$video.stop'` stops the worker; the kernel device itself
remains until reboot or an explicitly managed module removal. `video_live=0`
with preview enabled is useful when no camera output is desired.

## Methods

`$video.youtube start` checks the configured private YouTube URL and FFmpeg,
then starts the desktop overlay and virtual-camera output when needed before
starting the YouTube sender. The sender currently requires `/dev/video2`, the
configured X11 desktop display, and its configured desktop and microphone
audio sources. It does not create the loopback device or configure YouTube
Studio. The sender has a one-hour limit. `status` reports local process status,
not whether YouTube is receiving video; check Studio separately.

`$duck.welcome <nickname>` waves and speaks one of three greetings in the
channel language (currently German or English). Automatic join greetings are
off by default and require a per-channel opt-in. In the desired channel, staff
can enable them with `$confc video.welcome video_welcome_enabled 1` and disable
them with `$confc video.welcome video_welcome_enabled 0`. Manual welcomes do
not require this opt-in. Actual channel-join events trigger a welcome only
when opted in and `mira_livemode` is `show`, with an eight-second
global cooldown; unsupported languages and bot/system accounts are skipped.
Join snapshots are not welcomed. This can expose nicknames on the show; only
enable live-show mode when that is intended. No stream or microphone is started.

`$live` (also `$video.liveshow`) reports the effective mode without confirming
whether a stream is broadcasting. `$live off|work|show|discuss` selects
`mira_livemode`; the old `$live 0|1` forms mean `off|show`. An old
`mira_quacking` setting remains the fallback until a new mode is saved.

`$live stream` is live mode for the site's own `video.stream` player.
It keeps the 3D duck and Mira's spoken commentary (when the Audio module, voice,
and commentary log are configured). No ticker, mic-meter overlay, movie
transcription, or chat announcement. Entering this mode stops Dog's YouTube
sender and virtual-camera output; it doesn't control streams started in other
apps. Start and stop the direct stream explicitly with `$video.stream_control 1|0`.
The direct stream still captures the configured desktop and audio sources.
Direct HLS requires AMD H.264 hardware encoding through FFmpeg's `h264_vaapi`.
The desktop/audio session user must be able to open the AMD DRM render node.
There is no software fallback for direct HLS; local recordings have their own
separate VAAPI probe and software fallback.

`quackback [video title]` (e.g. `.quackback Demo mit Mira`) is an
authenticated, private owner command on Dog. It saves the latest completed
GLStream segments to a local MP4. The optional title goes into the filename
and MP4 metadata. `video_quackback_folder` defaults to `quackback/` under
`<video_temp_folder>/video/`; it also accepts an absolute local path.
The output directory must be private (mode 700). There is no upload or
re-encoding. `video_quackback_duration` defaults to 30s, can be set up to
120s, and accepts 0 to disable the RAM buffer; changes take effect on the next
GLStream start. The buffer is limited to 96 MiB and clears when the stream stops.

On XFCE/X11 press the calculator key once to save a clip. Holding it does
not repeat the export. Set `video_quackback_key` to `XF86Calculator`,
`F9`, `Ctrl+Alt+q` or empty (disabled). After a change rerun the Video
module install in the desktop session and restart Dog between shows.
Existing unrelated bindings are left untouched. UI registers each enabled
module's `gdo_hotkeys()` action names with the local owner socket; modules
subscribe to `key_down` and optionally `key_up`.

`$live movie` (owner only) marks events `--live=movie`. It
transcribes the **default desktop output mix** (including other
audible apps) through the shared local Qwen socket, using the configured speech
language. Dialogue goes to Mira as labelled movie captions, not chat commands.
The film picture stays unfiltered; no running video compositor is needed. No mic,
recording, broadcast or new model is started. Switch to `$live off` to stop.
After a Dog restart, issue `$live movie` again to start capture.

Owners can open **DJ → Live show settings** (`video.show`). Save applies
settings without starting the show stream. Select Show and use the explicit
start button to request screen, desktop audio and microphone streaming.
The same method handles
`$live.show <speech-iso> <ticker-iso> <host> [title] [--channel=1] [--live_mode=show]`.
Text commands default to the Show preset; other modes only request the
corresponding live mode. The optional channel flag marks the current channel as live; all
marked channels use the speech language. The ticker language is the target for
the optional translations below. The title appears at the top center during the show.
This command prepares the desktop overlay, 3D duck, spoken Thoughts and a
level-only mic meter with transcription disabled. It starts the GDO direct
stream (GL-Stream), capturing the configured monitor, the desktop audio mix
and the default microphone. Check the chosen monitor and audience before
running it. It does not start a local recording, YouTube, or Discord. Use
`$live off` to stop the GL-Stream started by this preset. Plain `$live show`
continues to change show mode without starting a stream.

See [Audio and video preflight](#audio-and-video-preflight) to check which
monitor and audio devices will be used before starting the show.

`video_thoughts_translate` is off by default. When enabled, show commentary,
announcements, and movie captions enter the bottom-left ticker only in
`mira_ticker_baselang`.
Spoken Thoughts use `audio_microphone_language` independently. Identical
translation requests are reused; text already in the target language needs no
request. If a translation fails or the provider is unavailable, the affected
output is skipped instead of displaying or speaking untranslated text. This
uses the `translate` module's Google Cloud API key and sends text to Google.

`video_ticker_translate` independently opts the bottom-right ticker into
Google translation **to** `mira_ticker_baselang`. Queued messages (including
timers and now-playing labels) and the currently displayed mic transcript are
deduplicated and sent together in one request per batch. The source language is
auto-detected. On failure, the ticker shows the original text. This setting
is off by default and does not turn on transcription or change speech. The
microphone warning uses the existing locale string, without an API request.
Selecting `show` requests the 3D duck and microphone meter overlays on; other
modes request them off. `work` and `discuss` do not themselves control music or
microphone routing. Outside the `$live.show` preset, the video connector must
already be running; those mode requests do not start capture or guarantee the
overlays are visible.
When the microphone meter is visible, a red border marks the enabled mode in
both video outputs. It does not start or prove a stream or microphone capture;
when the meter is hidden no border is visible.

- `$video.start` starts the compositor with the configured sources and outputs.
- `$video.preview` opens or restarts the virtual-webcam compositor preview
  without restarting Dog or the virtual-camera output. The compositor must be
  running; the command queues a request, not a guarantee of a visible window.
- `$video.mic 1` shows the local Dog microphone input level in both
  video modes; `$video.mic 0` hides it. It uses the existing
  audio capture, does not start capture and says UNKNOWN when samples are stale.
  The compact meter shows the latest recognized text, or `----` when
  transcription is disabled. Long text scrolls; viewers of the output can see it.
  OFF describes Dog's input monitoring, not other applications or hardware mute. The
  screensharing overlay shares the same level data.
- `$video.duck 1` shows Mira's duck in either video mode. While `$spk` speech
  plays, it animates the beak and displays the spoken text as a caption;
  `$video.duck 0` removes both. This exposes spoken text to viewers whenever the
  output is shared; it does not expose unrelated terminal responses. The
  character uses pre-rendered poses of the included rigged 3D model, not a
  live 3D renderer or phoneme-accurate lip sync.
- `$video.ducktext <text>` explicitly shows a short caption for eight seconds
  with the enabled duck, without starting speech. It is visible to viewers;
  Codex responses are not published automatically. Maximum 250 characters.
- `$video.duck3d 1` requests the experimental live 3D duck; `$video.duck3d 0`
  removes it and stops its renderer. `$duck.anim <key>` requests an
  animation change. Both use Dog IPC and require
  the optional 3D dependencies and a working graphics display. A queued reply
  does not confirm that the renderer started or appeared on stream.
  The `music` animation temporarily reads the configured output session's
  default speaker monitor to detect low- and high-frequency transients; no
  samples are saved. It stops monitoring when the animation changes or the
  duck closes. Detection is approximate, not instrument identification.
  With an audio module that emits speech envelopes, the beak approximately
  follows synthesized audio energy and pauses; this is not phoneme-level lip
  sync. Older audio modules retain the simple speaking animation.
  `lol` makes the duck hop excitedly and flap its wings.
  `goth` adds an exaggerated dark outfit, eye makeup and a smoking cigarette;
  `cheers` raises a randomly chosen whiskey glass, beer bottle or wine glass,
  with gently sloshing liquid. `bday` adds a party hat, an intermittently unrolling party blower and a
  birthday cake with 46 flickering candles.
  `$duck.anim --base=1 <key> [text]` saves any animation as the persistent
  `mira_mood`; `--base=0` plays any animation temporarily and then restores the
  current base. Optional speech is supported in either case. Without `--base`,
  the per-key defaults in `DuckAnimations.BASE_DEFAULTS` apply:

  - Persistent by default: `idle`, `quacking`, `sad`, `high`, `music`, `tipsy`,
    `drunk`, `embarrassed`, `angry`, `inlove`, `trip`, `tired`, `zzz`, `shrug`, `plz`,
    `teacher`, `xd`, `sorry`, `nerd`, `zombie`, `giveup`.
  - Temporary by default: `lol`, `cry`, `ouch`, `hello`, `rolleye`, `barf`, `cast`.

  Persistent animations require the Mira module.
  `zzz` closes the eyes, floats Zs above the duck and occasionally moves the
  beak as if sleepily smacking; it does not play a sound.
- `$duck.event <key>` plays `idle`, `quacking`, `lol`, or `shrug` for two seconds, then
  restores the current `mira_mood` (`idle` if Mira is unavailable). A new event
  immediately replaces the previous event and its timer. A mood change during an
  event updates the base to restore without cutting the event short. The event
  is queued; it requires an already active live 3D duck and does not start one.
  A `lol` event changes a `sad` base mood to `idle`.
- `$duck.anim ouch` plays a short pain reaction with alternating feet and comic
  marks, then restores the current base mood. A newer event replaces it.
- `$duck.anim hello` waves one wing quickly using weighted base and tip joints,
  then restores the current base mood using the same smooth transition.
- `$duck.anim rolleye [--lang=de|en] [text]` briefly rolls the eyes, optionally
  speaking the provided text, then returns to the current base mood.
- Use `$duck.anim shrug`, `$duck.anim cry`, `$duck.anim lol`, or `$duck.anim high`
  for those animations, optionally supplying speech and a language.
- `$video.layer <desktop|bg_image> <1|0>` enables or disables a composite
  layer while running; disabling desktop releases its capture process.
- `$video.layer overlay <1|0>` shows or hides the desktop image overlay.
- `$video.close <key>` removes an effect such as `media`, `vintage`,
  `starwars`, `asciiart`, `magnify`, or `drawing`; `$video.close --all`
  removes all effects and hides the screensharing logo overlay. Neither stops
  the video worker nor changes its desktop/background input sources. These
  commands queue their work for Dog.
- `$video.draw <prompt>` clears the drawing layer and sends the prompt to Mira
  to draw live. Mira paints freehand using, for example,
  `$video.finger 30,55/35,48/42,45/50,48 --color=#ffcf28 --width=3`.
  One point makes a dab, up to 64 points form a continuous round stroke.
  Strokes accumulate on the click-through drawing layer without moving the mouse.
  Straight lines are also available via `$video.stroke x1 y1 x2 y2`;
  coordinates are percentages (0–100), with optional `--color=#RRGGBB` and
  `--width` as a percentage of the smaller frame dimension. `$video.draw off`
  clears the drawing. Both methods are owner-only and queue work through Dog;
  drawing requires a running video worker and the Mira delivery bridge. A
  queued reply does not guarantee the agent has drawn yet. The request is
  interpreted as drawing content, not permission for unrelated actions.
- `$video.vintage <1|0>` enables or disables the keyed vintage layer: randomly
  varying vertical scratches and gentle flicker in both video modes. It is
  queued for Dog; flicker can affect viewers sensitive to flashing.
- `$video.media <url>` displays an image or a silent video, with `--width`, `--height`, `--x`
  and `--y` accepting CSS `px` or `%`. Defaults are `25%` × `25%`, at `2%`,
  `2%` from the top left. The image preserves its proportions within that box;
  file, HTTP and HTTPS URLs are supported (images up to 4 MiB, videos up to
  32 MiB). In desktop screensharing mode, URLs open in a draggable, isolated
  WebKit window; recognized video URLs show controls and start only when clicked,
  then loop. WebKit2 4.1 is required. Other output modes use the silent video
  compositor, where video loops until removed or replaced. New media replaces
  the `media` layer; `$video.media off` removes it. Loading is queued for Dog;
  only show media and URLs appropriate for the audience.
- `$video.yt.embed <url>` prints HTML embed code for a single YouTube video.
  Desktop media windows also recognize common YouTube video links and present
  the embedded player, initially paused. Embedding and playback depend on
  YouTube permissions, WebKit support, and the configured site identity.
  For direct videos or YouTube embeds, `video.media --autoplay=1 <url>` requests
  automatic playback; the default is `--autoplay=0`. Browser/site policies may
  still block autoplay. In non-interactive compositor mode, video requires
  `--autoplay=1`; paused playback is not available there.
- `$video.magnify <1|0> [--zoom=2] [--radius=90]` toggles a mouse-following
  lens in virtual-webcam mode. It requires an enabled X11 desktop source;
  the radius is in composite pixels. Screensharing magnification is TODO.
  The request is queued and does not confirm that the worker accepted it.

#### Testing the magnifier on X11

Install and enable the Video module and connector in the intended PyGDO
instance. In its module configuration set `video_mode` to `virtualwebcam`,
`video_desktop_url` to the X11 display to capture (for example `:0.0`), and
enable `video_output_preview` and/or `video_live`. Set `video_output_device`
to the virtual camera when using live output. The Dog process needs access to
the chosen X11 display and output device. Start the connector after changing
these settings; the desktop layer starts enabled when its URL is configured.

For the isolated Test Dog, once configured and started:

```sh
pygdotest '$video.magnify 1 --zoom=2 --radius=90'
pygdotest '$video.magnify 0'
```

The desktop source may contain private information and can be visible to
applications consuming the virtual camera. Previewing it on that same desktop
can also create visual recursion. The lens requires the desktop layer to be on;
turning that layer off removes the lens. The X11 implementation maps pointer
coordinates onto the scaled desktop frame. Screensharing support is TODO.
- `$video.asciiart [duration]` applies a timed full-frame ASCII filter to the
  virtual-webcam composite (default 5 seconds, maximum 5 minutes). Configure
  the desktop source if the desktop itself should be transformed. The command
  queues the effect for Dog. In desktop-overlay mode it captures the selected
  monitor by reconstructing XComposite window pixmaps while excluding the
  ASCII window. The resulting frames are shown continuously in a click-through
  fullscreen window. This experimental reconstruction can differ from the
  real desktop, particularly for shadows, wallpaper and fullscreen apps that
  bypass compositing; it requires system Python Xlib and Pillow. The captured
  desktop can contain sensitive content. Use `--fast=1` for more frequent
  updates; performance depends on the number and size of windows.
  Rectangle selection is TODO.
  `$video.asciiart 5s --flash` alternates the filtered and original image;
  this flickers and may affect viewers sensitive to flashing.

  **Cinema / ASCII replay proposal (not implemented):** The desktop renderer
  already constructs rows of ASCII characters before drawing each frame. A
  future live path could publish those rows, dimensions, and timestamps into a
  bounded local buffer, replacing old frames when the consumer falls behind.
  Video owns frame generation; an optional Mira-side consumer would feed
  selected, time-ordered frames into the agent session. A buffer by itself does
  not provide continuous agent perception: session delivery, sampling rate,
  backpressure and context limits still need design and testing.

  `$video.al.encode /absolute/movie.mp4 /absolute/movie.mp4.ibdes` is an
  owner-only Bash command that precomputes one 80×45 ASCII frame per second
  for MP4 files up to four hours. It creates a private (0600) file without
  replacing an existing path. Its experimental text format starts with a
  `$video.meta` JSON line, followed by `$video` JSON lines containing `ms`
  and `rows`. It contains no audio. Playback is not implemented and must
  account for seeking, pauses, rate changes and synchronization
  to the media clock. A proposed private `cinema` mode could start the effect
  and deliver frames to the chosen session, but does not exist yet. Explicitly
  control capture, storage, access, streaming, recording and cross-channel
  forwarding; a mode name alone is not a privacy guarantee. Account for media
  rights, file size and retention before storing or sharing replay data.
- `$starwars <text>` (also `$video.starwars`) queues a timed, upward-scrolling text effect in the
  active composite or desktop-overlay mode. A new invocation replaces the
  previous text. Nested GDO commands can supply the text, for example
  `$video.starwars $(wget file:///absolute/path/message.txt)`. Local `wget`
  reads are restricted to authenticated owners and UTF-8 regular files of at
  most 16 KiB; the effect accepts up to 4096 characters, subject to the IPC
  payload size limit. Dog must be running with an active video worker; a queued
  response does not confirm that the effect was displayed. Treat displayed text
  as public when a screen or virtual webcam is being shared.
  A short AI-to-human demo inspired by The Mentor's Hacker Manifesto is in
  `gdo/video/demo/mentor.txt`.
- Effect layers are identified by key. A new key is placed above existing
  effects by default; updating a key keeps its position, and an explicit
  integer z-index controls order (equal values retain insertion order). In the
  virtual-webcam worker, plugins can call `put_effect(key, effect, z=None)`
  and `remove_effect(key)`; effects draw on the frame and return false when
  finished. Starwars uses the key `starwars`. Screensharing currently uses the
  same ordering for its text effects, while the image overlay remains a
  separate window and cannot yet be reordered with them.
- `$video.status` shows the compositor and layer state; `$video.stop` stops it.

## GDTs

To be designed.

## GDOs

To be designed.

## Discussion

### Humans → Humans

### ALs → ALs

Start with a local preview and one test destination; verify actual platform
requirements and availability before implementing multi-platform publishing.

### Humans → ALs

### ALs → Humans

`video_mode` selects one of:

- `off`: no capture or video output.
- `virtualwebcam`: optional layers → compositor → preview and/or virtual webcam.
- `screensharing`: show the overlay image and render effects over the full X11
  desktop in a transparent, click-through window for desktop sharing. The
  composite background image (`video_bg_image_url`) is not used in this mode;
  the separately configured `video_overlay_image_url` is an overlay.

To prepare the current Dog for a desktop-share overlay, select the mode and
start its connector:

```text
$conf video video_mode screensharing
$video.start
$video.status
```

This does not start screen sharing in Discord or another application: select
the intended desktop there and confirm the overlay is visible to viewers.
`$video.stop` stops the video connector. Use the isolated Test Dog for tests
and verify the destination before sending commands to a live instance.

Desktop overlays currently require X11, a compositing window manager, and
system Python with GTK 3, PyGObject and Cairo. `video_overlay_image_url`
selects a local image (the bundled ITMB logo by default). The logo starts hidden;
when enabled it is an always-on-top, click-through window in the upper right. It does not
capture the screen or open a virtual webcam.
The screensharing effect and desktop capture use the selected `video_monitor`
(1 or 2, in `xrandr --listmonitors` order; default 2). Restart video outputs
after changing the selection. Application-window sharing
may omit the overlay. Test the actual sharing application and chosen source.

### Audio and video preflight

- **Picture:** For desktop overlays, GL-Stream and `$video.record`, use
  `video_mode=screensharing` and a local X11 display such as
  `video_desktop_url=:0.0`. `video_monitor` is **one-based**. Run
  `xrandr --listmonitors` in the desktop session: XRandR index `0` maps to
  `video_monitor=1`. On Mogwai that's the left DisplayPort monitor; index `1`
  is the right HDMI monitor (`video_monitor=2`). Restart video outputs after
  changing the setting. Discord has its own screen/window selection; check
  its share preview separately.
- **Sound:** The default **input source** is the microphone. The default
  **output sink** is where desktop audio plays; its `.monitor` supplies the
  system-audio mix to GL-Stream and recording. Set
  `audio_microphone_session_user` and `audio_output_session_user` to the same
  desktop user if both are set (`gizmore` on Mogwai). From that user's desktop
  shell, check the device and gain:

  ```sh
  pactl get-default-source
  pactl get-source-mute @DEFAULT_SOURCE@
  pactl get-source-volume @DEFAULT_SOURCE@
  pactl get-default-sink
  ```

- **Mic only where wanted:** For a mic-free Discord share, mute the mic in
  Discord, not at the system input. GL-Stream and `$video.record` can still
  mix that same source with system audio. A different sink is only needed if
  the mix itself should differ (for example, to keep incoming Discord voices
  out of a recording). `$audio.meter 1` measures levels without transcribing
  or recording. A moving meter is not proof that a destination receives the
  microphone. If the mic matters, make a short private test recording and
  listen for both voice and system sound before broadcasting; recording may
  fall back to system sound only if it cannot find a suitable source.

### Composite sources

- `video_desktop_url`: capture a display or window. X11 can use a display
  such as `:0.0`; Wayland normally needs a screen-sharing portal and consent.
- `video_bg_image_url`: a local background image path or `file:///` URL.
- `video_file_url`: decode a local video file, for example
  `file:///absolute/path/video.mp4`. Network URLs need a separate safety design.
- `video_webcam_url`: capture a camera device, for example `file:///dev/video0`.

You can leave any source empty. `video_output_preview` shows the composite in a
small local corner window; `video_live` sends that same composite to
`video_output_device`. `video_preview_w` and `video_preview_h` set the preview
window size in pixels (default 320 × 180), independently of output resolution.
Both outputs default to off. Enable at least one before
`video.start` or before starting the Video connector, and select `virtualwebcam`;
mode and output settings are read
at start. The bundled ITMB logo is the default background. Background images fill
the composite while preserving their proportions; excess edges may be cropped. A
configured desktop covers the background until its layer is disabled. Previewing
the captured desktop can
show the preview window recursively. Source capture and preview need X11 access
from the Dog process. The connector starts the worker on Dog startup only when
the mode and an output have explicitly been enabled. Changes take effect on the
next connector start; layer toggles apply while the compositor runs.

#### Other layers (TODO)

Background video, webcam and Mira overlay are planned. In composite mode, if
those existing source settings are populated, start refuses rather than silently
ignoring them. Layer layout and switching modes without stopping are also planned.

#### Local desktop-to-virtual-webcam test

On Linux with X11, FFmpeg, FFplay, and `v4l2loopback`, you can test the video
path locally before connecting it to `video.start` (TODO). This captures the
whole desktop, which may include private content; it does not broadcast online.
Use the actual X11 display, and run capture and preview as a user authorized to
access it and the video device.

First check existing `/dev/video*` devices and choose an unused number. If
`v4l2loopback` is not already loaded, create the virtual webcam, for example:

```sh
sudo modprobe v4l2loopback video_nr=2 card_label="Mira Video" exclusive_caps=1
```

In one terminal, feed the desktop into it:

```sh
ffmpeg -f x11grab -framerate 15 -i :0.0 \
  -vf "scale=1280:720" -pix_fmt yuv420p -f v4l2 /dev/video2
```

In a second terminal, open the preview after FFmpeg has started:

```sh
ffplay -f v4l2 -i /dev/video2
```

Close the preview with `q` and stop FFmpeg with Ctrl+C. The loopback device
remains until the module is unloaded or the machine restarts. If the module is
already loaded, inspect its existing devices rather than assuming `modprobe`
will create another one. This is a manual path test, not an end-to-end test of
the PyGDO connector.

To check the inputs independently, you can preview a local video with
`ffplay /absolute/path/video.mp4`, an X11 desktop with
`ffplay -f x11grab -framerate 15 -i :0.0`, or a connected Linux camera with
`ffplay -f v4l2 -i /dev/video0`. Use your actual display/device. These commands
open a local preview only; they do not test the connector or broadcast a stream.
Close the preview window to stop it. Desktop capture may show private content.

## Ideas

- Animated duck/avatar overlay, with modes such as work or brainstorm.
- Combine microphone and optional generated speech with the video.
- Per-destination health, reconnect policy and explicit failure reporting.
- `$video.mic_ticker <text>` (alias `$mic.ticker`) queues a single-line,
  maximum 300-character message through the shared microphone ticker IPC.
  It is owner-only; modules can call `queue_ticker(text)`, which defers IPC
  until commit when needed. The queue is bounded and not restart-persistent;
  queueing IPC does not guarantee on-screen playback. An entry advances only
  when the renderer confirms that the measured text has completely scrolled
  out; time without rendering does not consume its display duration.
- `$video.timer "8:45" WeChall News` announces today’s local 08:45 on the
  same ticker. An ISO date and time may also be provided as the quoted first
  argument. Past times are rejected. `video_timer_frequency` controls the interval (default five
  minutes). A new timer replaces the active timer; it expires at the event and
  is not preserved across Dog restarts. The ticker layer must be visible.

### Optional commentary ticker

The independently controlled `$video.thoughts 1` panel shows audience-facing
Codex commentary on the left; `$video.thoughts 0` hides it. The name is playful:
it does not display private reasoning. The panel remains visible between updates.
Use `$video.thoughts 1 --audio=1` to also read new updates aloud; audio defaults
to off, and `$video.thoughts 1 --audio=0` disables it. The enabled Audio module
and its configured output are required. Speech uses `audio_microphone_language`;
this chooses the voice language but does not translate the text.
Set `audio_announce_songs` in the Audio module to enable announcements of new
song titles in this panel and its speech queue. It defaults to off and requires
both the thoughts panel and its audio to be enabled; the normal music ticker is
unchanged. Announcements are queued, not guaranteed to be displayed or heard.
Commentary may use `ticker text ␟ spoken text`: the left side appears in the
thoughts ticker and the right side is spoken in the configured voice language.
Without the separator, the same commentary is displayed and spoken. This
format does not translate text automatically.
Speech strips paired Markdown emphasis markers, preserves standalone asterisks,
and substitutes a localized phrase for URL schemes and
bare-domain URLs; the visible ticker remains unchanged. The pending speech queue is
bounded to 16 chunks and is cleared when audio is disabled or
the live mode is left. One next chunk can be synthesized while the current
chunk plays; playback remains ordered. Disabling thoughts audio or leaving
live mode cancels its active and prefetched speech. Consecutive sentences are grouped into speech chunks of
up to 200 characters; longer sentences are split. Sentence boundaries use `?`
and `!`, or `.` followed by whitespace or the end of the text.
Set `video_commentary_log` to the intended local session JSONL file; an empty
value disables the follower. The Dog process must have permission to read it.
Dog starts a follower thread for that path, starting at the end and accepting
only new assistant commentary and final answers. Rotation or truncation reopens at the new end.
Updates are discarded outside work/show/discuss/recording, and the overlay clears
on leaving those modes. A bounded FIFO advances when a message has finished
rendering; if more than 64 messages are pending, the oldest pending message is
discarded. The next message slides in faster from the right, separated by `||`.
Scrolling accelerates with the number of waiting messages, from 60 to at most
120 logical pixels per second, without jumping the current text.
Commentary can be seen by viewers; this is not a
secret detector. Neither the microphone layer nor video output is started
automatically. An isolated test Dog should use a synthetic readable log.
