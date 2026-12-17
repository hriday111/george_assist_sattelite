# George Assist Satellite — first trial (2.2.1-george.1)

This local Home Assistant app is based on the two supplied upstream snapshots:
LVA commit a9363adc83906b06fe9829e9a89f37b4922293fb and Assist Satellite app
commit f7ca08e9b60206f15fbdd118608b01210b36e26d. The installed LVA package
reports 2.2.1+george.1. It is an experimental build for the Intel x86_64 HA host;
no official app is overwritten. No repository is published.

## Before installing

1. Make a Home Assistant backup of the official Assist Satellite app and your
   current configuration. Save its YAML separately.
2. On the existing ESPHome LVA device, note the entity IDs, the selected
   Assist pipeline(s), custom wake word and thresholds. The custom app is
   designed to use the same device identity and port (6053), so that the
   original entities may be reused. Do not delete the existing integration.
3. Disable Start on boot and Watchdog on the official app temporarily.
   Stop the official app. **Never run both apps simultaneously.**
4. In the HA Terminal & SSH app (not a shell inside Hermes), copy the original
   preferences and models, preserving the original data. First check that
   the source preferences exist and the destination does NOT yet exist:

       ls -l /share/assist_satellite/preferences.json
       ls -ld /share/george_assist_satellite

   If the second command says No such file or directory, copy:

       cp -a /share/assist_satellite /share/george_assist_satellite

   If the destination already exists, stop and inspect it instead of blindly
   overwriting any custom app settings. The preferences can contain mute
   state and thresholds, and an encryption key may be stored alongside
   them. Keep these files private and never paste keys into chat.
   Verify the copied custom files (JSON and TFLite):

       find /share/george_assist_satellite/wakewords/custom -type f
       ls -l /share/george_assist_satellite/preferences.json

   If your wake word was downloaded rather than custom, inspect the
   downloaded directory too. Do not upload the actual model cache.

## Install from a local folder

1. Unzip the package on your laptop. Copy the entire
   `george_assist_satellite` directory (including lva-src, rootfs, config.yaml
   and Dockerfile) into the HA host's `/addons/` directory, so the config
   path is `/addons/george_assist_satellite/config.yaml`. Use the Samba add-ons
   share or your existing HA file-transfer method. No sudo or modifying
   the Hermes container is required.
2. Open Settings → Apps → App store. Use the menu to check for updates/reload
   the app list. Find **George Assist Satellite (Experimental)** under local
   apps. Install it. Supervisor builds a separate Docker image; it needs
   Internet access to download the base image and Python packages. This can
   take several minutes. If installation fails, restore the original app
   and share the Supervisor build error (remove any credentials).
3. Open its Configuration tab, switch to YAML mode, and paste the contents
   of `George-configuration.yaml` that is in this package, then save.
   This config is based on the supplied YAML and screenshot, with these
   deliberate adjustments: microphone volume 100 instead of 1 because LVA
   uses 0–100; noise suppression 3 and AGC 1 from the integration screenshot;
   thinking sound on; missing sound paths now absolute. Reduce the mic volume
   if audio clips or speech sounds distorted. Leave the verification model
   as tiny initially. The copied preferences, not wake_word: okay_nabu, are
   expected to retain the selected custom model. If the copied preference
   state is muted (as in the screenshot), the new instance starts muted.
4. Start George. The first startup downloads Faster Whisper Tiny (no API key)
   into /share/george_assist_satellite/model_cache. Wait for
   `George verifier: model ready`, then `Server started` may already have
   appeared or discovery may occur shortly after the microphone is ready.
   The same host address and MAC are intentionally used. If ESPHome
   reconnects, confirm the existing device is available. If HA shows a
   discovery notification, check it against the existing LVA; do not create
   a second integration for the same device. If needed, reload the existing
   ESPHome integration after the old app has stopped.

## Test in order

- In the LVA device page verify Voice Pipeline = Standard, Hermes selected,
  wake word 1 = your actual George (OWW) model, sensitivity 0.80, wake
  word 2 = No wake word. The secondary verification sensor remains
  **Standard** because this custom gate runs before that pipeline.
- Set Mute off. Say "Hej George", then ask a question after the chime.
  Logs should include "George verifier: checking" and "ACCEPTED", then the
  normal VoiceAssistant events. Test with both household members, quiet
  speech, distance, and a noisy TV; verify real activation latency.
- Test utterances resembling the wake word. If openWakeWord produces a hit,
  the gate should log "REJECTED" with no chime and no HA Assist run.
  If openWakeWord does not produce a hit, there is nothing to verify.
- Enable Mute and say the exact wake word. There should be no new local
  verification candidate, wake sound or HA RUN_START. Turn mute off again,
  test immediately and test muting while a candidate is being verified.
- Ask a question immediately after "Hej George". Both processed and raw
  post-detection audio are replayed in order after the gate accepts. There
  may still be a cut at the first-stage detection boundary; wait for the
  chime if words are lost. Check long questions with the existing HA
  Finished speaking detection setting set to Relaxed if desired.
- Keep the official app stopped during the trial. Only enable Start on boot
  for the custom app after verifying that it behaves reliably.

## Rollback

Stop the custom app and disable its Start on boot/Watchdog. Start the
original official app and restore its previous Start on boot/Watchdog
settings. Its original preference directory and model files were not
modified by this app. If needed reload the original ESPHome integration.
The temporary custom app can remain installed but stopped.

You can also turn off wake_word_verification_enabled on the custom app
and restart to compare its behavior without the new verifier. Remote
manual Start conversation, announcements, stop words and the normal Assist
agent are not subject to the gate. If changing to another wake-word model,
remember that the verifier accepts only the configured phrases: out of the
box it is specifically for George. Keep the Voice Pipeline on Standard
and listen_during_wake_sound true while verification is enabled.

## What was validated / limitations

- Eight new isolated unit tests passed (including cancellation, timeout,
  ordered post-detection audio, prefix and punctuation normalization).
  Python syntax compilation, option/schema key consistency, YAML parsing
  and shell syntax checks passed.
- The upstream lint and full test commands were attempted but the isolated
  environment lacks pytest, linters and LVA hardware dependencies. A package
  installation attempt was unsuccessful. No Docker executable or audio
  hardware was available. Therefore the Docker build, end-to-end integration,
  real recognition accuracy, audio buffer delivery to HA, and actual latency
  on the i5 host are **not verified**.
- A wake-word score is not a verified wake; the upstream source already
  logs model scores while muted but rejects the actual pipeline start.
  The custom verifier is stricter: it pauses wake-word scoring while muted
  and invalidates pending verdicts on mute/unmute. This does not resolve any
  separate problem in another satellite or prove hardware-level mute.
- Model downloads and dependency downloads need Internet; the audio
  transcription itself is local. Audio is held temporarily in memory for
  candidate verification. No verifier clip or transcript is saved by this
  code. The underlying HA pipeline still uses your selected STT/TTS provider.
- The verifier uses a conservative transcript-prefix rule. It can miss soft
  speech, a partially detected wake word, or wake words preceded by TV
  dialogue, and can accept TV audio that really contains the wake phrase.
  It is not speaker verification or a security control. Tune the first-stage
  threshold separately. A slow/failed inference rejects the candidate; a
  stuck worker prevents new verification until it finishes or the app is
  restarted. No extra recorded 2.5 seconds are waited for: we use pre-roll.
- End-of-command detection is still owned by HA/your selected pipeline. The
  custom verifier does not change it.
- No existing end-to-end tests were modified. Full regression and
  real-device testing remain necessary before production.
