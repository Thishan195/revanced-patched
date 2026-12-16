# revanced-patched

Weekly auto-patch pipeline: every Monday ~09:00 Asia/Colombo, GitHub
Actions checks [anddea/revanced-patches](https://github.com/anddea/revanced-patches)
for a new release. If there is one, it patches a compatible YouTube
APK with the Reseam CLI (GmsCore support, package
`com.thishan.youtube`) and publishes universal / arm64-v8a /
armeabi-v7a / x86 / x86_64 APKs to Releases (x86 variants for
Chromebook / PC Android emulators, derived from the universal
APK by stripping the other ABIs' libraries and re-signing).
Build history is recorded in `logs/patch-log.json`; already-built patch versions are skipped.

Manual run: Actions → "Weekly ReVanced patch" → Run workflow
(tick *force* to rebuild the current patch version).

Sign-in needs a GmsCore / MicroG app installed on the phone.
Private repo — patched APKs live in Releases only, never in git.
