# revanced-patched

Weekly auto-patch pipeline: every Monday ~09:00 Asia/Colombo, GitHub
Actions checks [anddea/revanced-patches](https://github.com/anddea/revanced-patches)
for a new release. If there is one, it patches compatible YouTube and
YouTube Music APKs with the Reseam CLI (GmsCore support, packages
`com.thishan.youtube` / `com.thishan.music`) and publishes them to
Releases. Original APKs are verified Google-signed (pinned certs)
before patching; already-built patch versions are skipped. Build
history is recorded in `logs/patch-log.json`.

Variants:
- YouTube: universal / arm64-v8a / armeabi-v7a / x86 / x86_64
  (x86 variants for Chromebook / PC Android emulators, derived from
  the universal APK by stripping the other ABIs' libraries and
  re-signing).
- YouTube Music: universal / arm64-v8a / armeabi-v7a. Google ships
  no x86/x86_64 Music build, and Music originals are per-arch XAPK
  bundles, so each ARM variant is patched from its own verified
  original (splits merged into one APK first) and the universal
  APK combines both ARM library sets.

Manual run: Actions → "Weekly ReVanced patch" → Run workflow
(tick *force* to rebuild the current patch version, *prerelease*
to publish as a pre-release).

Sign-in needs a GmsCore / MicroG app installed on the phone.
Private repo — patched APKs live in Releases only, never in git.
