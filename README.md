<div align="center">

<img src="assets/banner.jpg" alt="YouTube & Music, patched automatically" width="100%" />

<br>

<img src="assets/icon.jpg" alt="ReVanced Builds icon" width="96" />


# 🧩 revanced-patched

**Pre-built YouTube & YouTube Music APKs, patched with ReVanced Extended (RVX) patches — checked and rebuilt automatically every day.**

<br>

<!-- Badges: shields.io cannot read private repositories, so the
     release / workflow / downloads badges below only render once
     this repo is made public. -->
<a href="https://github.com/Thishan195/revanced-patched/releases"><img src="https://img.shields.io/github/v/release/Thishan195/revanced-patched?include_prereleases&style=for-the-badge&logo=github&label=Latest%20Release" alt="Latest Release" /></a>
<a href="https://github.com/Thishan195/revanced-patched/actions/workflows/weekly-patch.yml"><img src="https://img.shields.io/github/actions/workflow/status/Thishan195/revanced-patched/weekly-patch.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=Daily%20Patch" alt="Daily Patch workflow" /></a>
<a href="https://github.com/Thishan195/revanced-patched/releases"><img src="https://img.shields.io/github/downloads/Thishan195/revanced-patched/total?style=for-the-badge&logo=github&label=Downloads" alt="Downloads" /></a>
<br>
<a href="https://github.com/anddea/revanced-patches"><img src="https://img.shields.io/badge/Patches-anddea%2Frevanced--patches-8A2BE2?style=for-the-badge&logo=github" alt="Upstream patches" /></a>
<img src="https://img.shields.io/badge/Apps-YouTube%20%2B%20YouTube%20Music-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="YouTube and YouTube Music" />
<a href="https://github.com/anddea/revanced-patches/blob/main/LICENSE"><img src="https://img.shields.io/badge/Upstream%20Patches-GPL--3.0-blue?style=for-the-badge" alt="Upstream patches license GPL-3.0" /></a>

</div>

---

> ⚠️ **Unofficial build notice**
> This is a personal, automated build pipeline. It is **not affiliated with or endorsed by** Google, YouTube, ReVanced, or the RVX patch authors. All credit for the patches and tools belongs to their respective developers.

---

## 📦 About

Every **day around 09:00 (Asia/Colombo)**, GitHub Actions checks
[anddea/revanced-patches](https://github.com/anddea/revanced-patches) for a new
RVX patch release. When one appears, compatible original YouTube and YouTube
Music APKs are patched with the Reseam CLI and published to
[Releases](https://github.com/Thishan195/revanced-patched/releases) — no manual
patching needed.

Before anything is patched, the original APKs are verified as genuinely
Google-signed (pinned signing certificates, exact package and version). A
download that fails that check is rejected, so a fake or tampered "original"
never makes it into a build. Patch versions that were already built are
skipped, and every build is recorded in
[`logs/patch-log.json`](logs/patch-log.json).

The patched apps use their own package names, so they install alongside the
official apps instead of replacing them:

| App | Package name |
| --- | --- |
| YouTube | `com.thishan.youtube` |
| YouTube Music | `com.thishan.music` |

---

## ✨ Features

Whatever the upstream RVX patches provide for the target app versions, including:

- Ad-free playback, SponsorBlock and Return YouTube Dislike
- Background playback and Picture-in-Picture
- Extensive in-app customisation under the **RVX settings** menu
- YouTube Music extras such as downloads, SponsorBlock and track crossfade
- Works without root — sign-in goes through GmsCore / MicroG

---

## 📥 Downloads

> **Easier download page: [rvx.us.ci](https://rvx.us.ci)** — same builds, with sizes and changelog.

> **What's inside?** See **[FEATURES.md](FEATURES.md)** for the feature list with screenshots.

➡️ **Releases:** https://github.com/Thishan195/revanced-patched/releases

Pick the variant that matches your device:

| App | Variants | Which one? |
| --- | --- | --- |
| **YouTube** | `universal` · `arm64-v8a` · `armeabi-v7a` · `x86` · `x86_64` | Most modern phones: **arm64-v8a**. Older 32-bit phones: **armeabi-v7a**. Chromebook / PC Android emulator: **x86_64** (or x86). Not sure: **universal** works everywhere, it's just bigger. |
| **YouTube Music** | `universal` · `arm64-v8a` · `armeabi-v7a` | Same rule as above. There is no x86/x86_64 Music build because Google does not ship one. |

> ⚠️ **GmsCore / MicroG required for sign-in**
> These builds use GmsCore support instead of Google Play Services, so install a
> GmsCore / MicroG app first if you want to sign in:
> https://github.com/ReVanced/GmsCore/releases

---

## 📱 Installation

<details>
<summary><strong>Click to expand</strong></summary>

1. Install **GmsCore / MicroG** (needed for sign-in; skip only if you never sign in)
2. Download the APK variant for your device from **Releases**
3. Install it — it sits next to the official app, nothing is overwritten
4. Open it and sign in through GmsCore
5. Done — tweak anything under the in-app **RVX settings**

Updating: install the newer release APK over the old one. Every build is signed
with the same key, so updates install in place and keep your settings.

</details>

---

## ⚙️ How the automation works

<details>
<summary><strong>Pipeline details</strong></summary>

- **Schedule:** daily, ~09:00 Asia/Colombo, plus manual runs from
  Actions → *Daily ReVanced patch* → *Run workflow*
  (tick *force* to rebuild the current patch version, *prerelease* to publish
  as a pre-release).
- **Upstream check:** the latest anddea/revanced-patches release is compared
  against `logs/patch-log.json`; if it was already built, the run ends quietly.
- **Originals:** the newest patch-compatible YouTube / YouTube Music versions
  are fetched and verified Google-signed (pinned certs) before patching.
  Music originals arrive as per-arch XAPK bundles, so each ARM variant is
  patched from its own verified original with splits merged into a single APK;
  the universal Music APK combines both ARM library sets.
- **x86 variants:** YouTube's x86 / x86_64 APKs are derived from the universal
  APK by keeping only that ABI's libraries and re-signing with the same key.
- **Output:** patched APKs are published to Releases only — never committed to
  git — and the build is appended to `logs/patch-log.json`.

</details>

---

## 🔧 Troubleshooting

<details>
<summary><strong>Common issues</strong></summary>

**Can't sign in / account error**
- Make sure GmsCore / MicroG is installed, up to date, and signed in there first.

**App won't install**
- You probably grabbed the wrong variant — try `universal`, or check whether
  your device is arm64-v8a vs armeabi-v7a.
- An older build signed with a different key (e.g. from another builder) must
  be uninstalled first; builds from this repo all share one key.

**Videos won't play**
- Check your connection, then clear the app's cache and retry.
- Some playback issues come from the upstream patches themselves — check
  [anddea/revanced-patches](https://github.com/anddea/revanced-patches/issues)
  before assuming it's this pipeline.

</details>

---

## ❤️ Credits

<details>
<summary><strong>Upstream projects</strong></summary>

- **anddea** — [ReVanced Extended (RVX) patches](https://github.com/anddea/revanced-patches) (GPL-3.0)
- **ReVanced Team** — the original ReVanced project, patches and GmsCore
- **inotia00** — original ReVanced Extended
- Everyone whose open-source tooling makes automated patching possible

This repo only automates building with those publicly available patches and
tools; it does not develop patches of its own.

</details>

---

<div align="center">

⚠️ **Disclaimer**
YouTube and YouTube Music are trademarks of Google LLC. This project is not
affiliated with Google, ReVanced, or RVX. Patched APKs are provided as-is,
built from publicly available patches — use at your own risk, and support the
upstream projects if you can.

</div>

## 🌟 Star History

<a href="https://www.star-history.com/#Thishan195/revanced-patched&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Thishan195/revanced-patched&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=Thishan195/revanced-patched&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=Thishan195/revanced-patched&type=date&legend=top-left" />
 </picture>
</a>
