#!/usr/bin/env python3
"""Weekly ReVanced Extended (anddea) YouTube + YouTube Music builder.

Checks anddea/revanced-patches latest release, compares with
logs/patch-log.json, and if new (or the last entry has no Music
build yet): downloads compatible original APKs (apkeep/APKPure
mirror), VERIFIES they are Google-signed (pinned cert digests per
app, package + version checked, rejected on mismatch), patches
them with the Reseam CLI version matching the bundle's engine
(GmsCore support; packages com.thishan.youtube / com.thishan.music),
signed with our keystore.

YouTube: universal / arm64-v8a / armeabi-v7a / x86 / x86_64. The
x86 variants (Chromebook / PC Android emulator) are derived from
the universal APK by stripping the other ABIs' native libraries
and re-signing with the same key: Reseam native-code patches only
edit ARM libraries and fail when patching for a non-ARM device
ABI, while the universal build already carries x86/x86_64 libs.

YouTube Music: originals are per-arch XAPK bundles (base + language
/density splits, arch libs in the base) and Google ships no
x86/x86_64 Music build, so variants are arm64-v8a / armeabi-v7a
(each patched from its own verified original; the XAPK base is
signature-verified before APKEditor merges the splits into one
APK) plus a universal APK combining both ARM lib sets. A Music
version is only used when both arch originals exist.

Outputs (when a build happens):
  dist/youtube-<yt>-rvx-<patch>-{universal,arm64-v8a,armeabi-v7a,x86,x86_64}.apk
  dist/youtube-music-<music>-rvx-<patch>-{universal,arm64-v8a,armeabi-v7a}.apk
  build-info.json {patch_version, youtube_version, music_version,
                   release_tag, prerelease, assets}
  upstream-notes.md  release notes of the exact anddea release
                   used, for inclusion in our release description
GitHub Actions outputs: skip=true|false, plus build-info fields.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
DIST = ROOT / "dist"
LOG_FILE = ROOT / "logs" / "patch-log.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
APPS = {
    "youtube": {
        "slug": "youtube", "name": "YouTube",
        "orig_package": "com.google.android.youtube",
        "package": "com.thishan.youtube",
        "gms_patch": "app.morphe.patches.youtube.utils.gms.gmsCoreSupportPatch",
        # Pinned Google certs (rotation: minSdk>=33 and older),
        # verified 2026-12-16 on 21.13.164 / 20.21.37 originals.
        "certs": {
            "5aad2bee6db95d17e05a08d7d1e64c10a1511879154483916b6ae6c7fd9cb0c6",
            "3d7a1223019aa39d9ea0e3436ab7c0896bfb4fb679f4de5fe7c23f326c8f994a",
        },
    },
    "music": {
        "slug": "youtube-music", "name": "YouTube Music",
        "orig_package": "com.google.android.apps.youtube.music",
        "package": "com.thishan.music",
        "gms_patch": "app.morphe.patches.music.utils.gms.gmsCoreSupportPatch",
        # Pinned Google certs (minSdk>=33 rotation + CN=ytmusic),
        # verified 2026-12-16 on 8.30.54 and 9.40.51 originals.
        "certs": {
            "6a2f65ec694a6a632acdcb5080912a565f903d4b8d83f0eb8e44fbdf2660d8e1",
            "a2a1ad7ba7f41dfca4514e2afeb90691719af6d0fdbed4b09bbf0ed897701ceb",
        },
    },
}
# Both GmsCore patches take both package-name options; set both in
# every build so YouTube <-> Music interop uses our package names.
GMS_OPTIONS = [
    "packageNameYouTube=com.thishan.youtube",
    "packageNameYouTubeMusic=com.thishan.music",
]
VARIANTS = [("universal", None), ("arm64-v8a", "arm64-v8a"),
            ("armeabi-v7a", "armeabi-v7a")]
# Derived from the universal APK (strip + re-sign), not Reseam --abi:
# native-code patches fail for non-ARM device ABIs. See docstring.
DERIVED_VARIANTS = [("x86", "x86"), ("x86_64", "x86_64")]
KEY_ALIAS = "revanced"
MUSIC_ARCHES = ["arm64-v8a", "armeabi-v7a"]


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run(cmd, check=True, text=True, **kw)


def fetch(url, dest=None, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    if dest:
        Path(dest).write_bytes(data)
    return data


def gh_api(path):
    headers = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return json.loads(fetch(f"https://api.github.com/{path}", headers=headers))


def set_output(**kv):
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")
    print("outputs:", kv)


def android_tool(name):
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if home:
        cands = sorted(Path(home).glob(f"build-tools/*/{name}"))
        if cands:
            return str(cands[-1])
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"{name} not found (ANDROID_HOME={home})")


def download_release_asset(repo, tag, asset_name, dest):
    rel = gh_api(f"repos/{repo}/releases/tags/{tag}")
    url = next(a["browser_download_url"] for a in rel["assets"]
               if a["name"] == asset_name)
    fetch(url, dest)
    return dest


def write_upstream_notes(rel, patch_version):
    """Save the changelog of the exact upstream release being built.

    Uses the release object fetched at build start (not a fresh
    "latest" lookup at publish time), so the notes always match the
    patch version actually applied, even if upstream publishes a
    newer release while the build runs.
    """
    tag = rel.get("tag_name", "")
    if tag.lstrip("v") != patch_version:
        raise RuntimeError(
            f"Upstream notes version mismatch: {tag} != {patch_version}")
    url = rel.get("html_url") or (
        f"https://github.com/anddea/revanced-patches/releases/tag/{tag}")
    body = (rel.get("body") or "").strip()
    if not body:
        body = "_No changelog was published for this upstream release._"
    notes = (
        "\n---\n\n"
        f"## Upstream patches changelog\n\n"
        f"Release notes from [anddea/revanced-patches {tag}]({url}), "
        f"the exact patch version used for this build:\n\n"
        f"{body}\n")
    (ROOT / "upstream-notes.md").write_text(notes)
    print(f"Wrote upstream-notes.md for {tag} ({len(notes)} chars)")


def main():
    force = os.environ.get("FORCE", "false").lower() == "true"
    WORK.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)

    rel = gh_api("repos/anddea/revanced-patches/releases/latest")
    patch_version = rel["tag_name"].lstrip("v")
    assets = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
    print(f"anddea latest: {rel['tag_name']} assets={list(assets)}")

    log = json.loads(LOG_FILE.read_text()) if LOG_FILE.exists() else {"entries": []}
    done = [e for e in log["entries"] if e.get("status") == "success"]
    if (done and done[-1]["patch_version"] == patch_version
            and done[-1].get("music_version") and not force):
        print(f"Already built patch {patch_version}; skipping.")
        set_output(skip="true", patch_version=patch_version)
        return

    fetch(assets["patches.json"], WORK / "patches.json")
    index = json.loads((WORK / "patches.json").read_text())
    public_key = index["bundle"]["public_key"]
    bundle_url = assets.get("rvx-patches.reseam") or index["releases"][0]["download_url"]
    fetch(bundle_url, WORK / "rvx-patches.reseam")

    versions = {}
    for key, app in APPS.items():
        for p in index["releases"][0]["patches"]:
            if p["id"] == app["gms_patch"]:
                for pkg in p["compatibility"]["packages"]:
                    if pkg["package"] == app["orig_package"]:
                        versions[key] = pkg["versions"]
        if not versions.get(key):
            raise RuntimeError(f"No {app['name']} versions in patches.json")
        print(f"Compatible {app['name']} versions:", versions[key])

    # Reseam CLI matching the bundle engine version (a newer CLI can
    # break older bundles). Bootstrap with latest to read the bundle.
    rrel = gh_api("repos/Reseam/reseam/releases/latest")
    download_release_asset("Reseam/reseam", rrel["tag_name"],
                           "reseam-linux-x64", WORK / "reseam")
    os.chmod(WORK / "reseam", 0o755)
    listing = subprocess.run(
        [str(WORK / "reseam"), "bundle", "list", "--verbose",
         str(WORK / "rvx-patches.reseam")],
        capture_output=True, text=True, check=True).stdout
    m = re.search(r"^engine:\s*(\S+)", listing, re.M)
    engine = m.group(1) if m else None
    print("Bundle engine:", engine, "| latest CLI:", rrel["tag_name"])
    if engine and f"v{engine}" != rrel["tag_name"]:
        download_release_asset("Reseam/reseam", f"v{engine}",
                               "reseam-linux-x64", WORK / "reseam")
        os.chmod(WORK / "reseam", 0o755)
        print(f"Using Reseam CLI v{engine} to match bundle")

    # apkeep for downloading the original APK
    arel = gh_api("repos/EFForg/apkeep/releases/latest")
    download_release_asset("EFForg/apkeep", arel["tag_name"],
                           "apkeep-x86_64-unknown-linux-gnu", WORK / "apkeep")
    os.chmod(WORK / "apkeep", 0o755)
    print("apkeep:", arel["tag_name"])

    ks_b64 = os.environ["RESEAM_KEYSTORE_BASE64"]
    ks_pass = os.environ["RESEAM_KEYSTORE_PASSWORD"]
    (WORK / "keystore.p12").write_bytes(base64.b64decode(ks_b64))

    built = {}
    for key, app in APPS.items():
        errors = []
        for ver in versions[key]:
            try:
                if key == "youtube":
                    build_youtube(ver, patch_version, public_key, ks_pass)
                else:
                    build_music(ver, patch_version, public_key, ks_pass)
            except Exception as e:  # try next compatible version
                print(f"::warning::{app['name']} {ver} failed: {e}")
                errors.append(f"{ver}: {e}")
                for f in DIST.glob(f"{app['slug']}-*.apk"):
                    if key == "youtube" and f.name.startswith("youtube-music-"):
                        continue
                    f.unlink()
                continue
            built[key] = ver
            break
        if key not in built:
            raise RuntimeError(
                f"All {app['name']} versions failed: " + " | ".join(errors))

    prerelease = os.environ.get("PRERELEASE", "false").lower() == "true"
    tag = (f"rvx-{patch_version}-youtube-{built['youtube']}"
           f"-music-{built['music']}" + ("-pre" if prerelease else ""))
    info = {"patch_version": patch_version,
            "youtube_version": built["youtube"],
            "music_version": built["music"],
            "release_tag": tag,
            "prerelease": str(prerelease).lower(),
            "assets": sorted(p.name for p in DIST.glob("*.apk"))}
    write_upstream_notes(rel, patch_version)
    (ROOT / "build-info.json").write_text(json.dumps(info, indent=2))
    set_output(skip="false", **{k: v for k, v in info.items()
                                 if k != "assets"})
    print("BUILD OK", info)


def badging(apk):
    return subprocess.run(
        [android_tool("aapt"), "dump", "badging", str(apk)],
        capture_output=True, text=True, check=True).stdout


def verify_original(apk, app, ver):
    """Reject unless package/version match and signer is pinned Google."""
    m = re.search(r"package: name='([^']+)' versionCode='(\d+)' "
                  r"versionName='([^']+)'", badging(apk))
    if not m or m.group(1) != app["orig_package"] or m.group(3) != ver:
        raise RuntimeError(
            f"Original {app['name']} identity mismatch: "
            f"{m.groups() if m else 'unparseable badging'}")
    digests = signer_digests(apk)
    # Source-stamp signer is also Google but not the app signer; the
    # app signer digests must intersect the pinned set.
    if not (digests & app["certs"]):
        raise RuntimeError(f"Signer is not pinned Google cert: {digests}")
    print(f"Verified original Google-signed {app['name']} {ver}, "
          f"certs={digests}")


def download_original(app, ver, arch=None):
    """Download original via apkeep; return a single patchable APK.

    XAPK bundles: the base APK inside is signature-verified first,
    then APKEditor merges base + splits into one APK (the merged
    file's own signature no longer verifies, which is expected;
    trust comes from the verified base + config splits of the same
    bundle, and Reseam re-signs the patched output anyway).
    """
    dl = WORK / f"dl-{app['slug']}-{ver}-{arch or 'default'}"
    if dl.exists():
        shutil.rmtree(dl)
    dl.mkdir(parents=True)
    opts = "acknowledge_dangers=true" + (f",arch={arch}" if arch else "")
    print(f"Downloading original {app['name']} {ver} arch={arch} "
          f"via apkeep (APKPure mirror)")
    run([str(WORK / "apkeep"), "-a", f"{app['orig_package']}@{ver}",
         "-d", "apk-pure", "-o", opts, str(dl)])
    files = [p for p in dl.iterdir() if p.suffix in (".apk", ".xapk")]
    if len(files) != 1:
        raise RuntimeError(f"apkeep produced {files}, expected one file")
    src = files[0]
    if src.suffix == ".apk":
        verify_original(src, app, ver)
        return src
    # XAPK: verify base, then merge splits into a single APK.
    with zipfile.ZipFile(src) as z:
        bases = [n for n in z.namelist()
                 if n.endswith(".apk") and not n.startswith("config.")]
        if len(bases) != 1:
            raise RuntimeError(f"XAPK base candidates: {bases}")
        base = dl / "base.apk"
        base.write_bytes(z.read(bases[0]))
    verify_original(base, app, ver)
    jar = WORK / "APKEditor.jar"
    if not jar.exists():
        rel = gh_api("repos/REAndroid/APKEditor/releases/latest")
        asset = next(a["name"] for a in rel["assets"]
                     if a["name"].endswith(".jar"))
        download_release_asset("REAndroid/APKEditor", rel["tag_name"],
                               asset, jar)
        print("APKEditor:", rel["tag_name"], asset)
    merged = dl / "merged.apk"
    run(["java", "-jar", str(jar), "m", "-i", str(src),
         "-o", str(merged)])
    m = re.search(r"package: name='([^']+)' versionCode='\d+' "
                  r"versionName='([^']+)'", badging(merged))
    if not m or m.group(1) != app["orig_package"] or m.group(2) != ver:
        raise RuntimeError(f"Merged APK identity mismatch: {m}")
    print(f"Merged XAPK splits into single APK for {app['name']} {ver}")
    return merged


def patch_one(app, src, final, abi, public_key, ks_pass):
    cmd = [str(WORK / "reseam"), "patch",
           "--bundle", str(WORK / "rvx-patches.reseam"),
           "--trust", public_key,
           "--keystore", str(WORK / "keystore.p12"),
           "--preset", "recommended",
           "--enable", app["gms_patch"]]
    for opt in GMS_OPTIONS:
        cmd += ["--option", f"{app['gms_patch']}.{opt}"]
    cmd += ["--output", str(final)]
    if abi:
        cmd += ["--abi", abi]
    cmd.append(str(src))
    env = {**os.environ, "RESEAM_KEYSTORE_PASSWORD": ks_pass}
    run(cmd, env=env)
    verify_final(final, app, [abi] if abi else None)


def build_youtube(yt, patch_version, public_key, ks_pass):
    app = APPS["youtube"]
    src = download_original(app, yt)
    # YouTube originals from APKPure can be XAPK bundles whose base
    # is a single arch; the universal variant needs all ABIs' libs.
    with zipfile.ZipFile(src) as z:
        libs = {n.split("/")[1] for n in z.namelist()
                if n.startswith("lib/") and n.count("/") >= 2}
    need = {"arm64-v8a", "armeabi-v7a", "x86", "x86_64"}
    if not need <= libs:
        raise RuntimeError(f"YouTube {yt} libs {libs}, need {need}")
    for label, abi in VARIANTS:
        final = DIST / f"youtube-{yt}-rvx-{patch_version}-{label}.apk"
        patch_one(app, src, final, abi, public_key, ks_pass)
    universal = DIST / f"youtube-{yt}-rvx-{patch_version}-universal.apk"
    for label, abi in DERIVED_VARIANTS:
        final = DIST / f"youtube-{yt}-rvx-{patch_version}-{label}.apk"
        derive_abi_variant(universal, final, abi, ks_pass)
        verify_final(final, app, [abi])


def build_music(ver, patch_version, public_key, ks_pass):
    app = APPS["music"]
    patched = {}
    for abi in MUSIC_ARCHES:
        src = download_original(app, ver, arch=abi)
        final = DIST / f"youtube-music-{ver}-rvx-{patch_version}-{abi}.apk"
        patch_one(app, src, final, abi, public_key, ks_pass)
        patched[abi] = final
    universal = DIST / f"youtube-music-{ver}-rvx-{patch_version}-universal.apk"
    combine_universal(patched["arm64-v8a"], patched["armeabi-v7a"],
                      universal, ks_pass)
    verify_final(universal, app, MUSIC_ARCHES)


def combine_universal(arm64_apk, armv7_apk, final, ks_pass):
    """Universal Music APK: arm64 build + armeabi-v7a native libs."""
    unsigned = WORK / "music-universal-unsigned.apk"
    aligned = WORK / "music-universal-aligned.apk"
    sig_exts = {"SF", "RSA", "DSA", "EC", "MF"}
    added = 0
    with zipfile.ZipFile(arm64_apk) as zin, \
            zipfile.ZipFile(unsigned, "w") as zout:
        for item in zin.infolist():
            name = item.filename
            if (name.startswith("META-INF/") and "/" not in name[9:]
                    and name.rsplit(".", 1)[-1].upper() in sig_exts):
                continue
            info = zipfile.ZipInfo(name, date_time=item.date_time)
            info.compress_type = item.compress_type
            info.external_attr = item.external_attr
            info.create_system = item.create_system
            with zin.open(item) as f:
                zout.writestr(info, f.read())
        with zipfile.ZipFile(armv7_apk) as z7:
            for item in z7.infolist():
                if not item.filename.startswith("lib/armeabi-v7a/"):
                    continue
                added += 1
                info = zipfile.ZipInfo(item.filename,
                                       date_time=item.date_time)
                info.compress_type = item.compress_type
                info.external_attr = item.external_attr
                info.create_system = item.create_system
                with z7.open(item) as f:
                    zout.writestr(info, f.read())
    if not added:
        raise RuntimeError("armeabi-v7a build has no native libraries")
    sign_derived(unsigned, aligned, final, arm64_apk, ks_pass)


def sign_derived(unsigned, aligned, final, reference, ks_pass):
    run([android_tool("zipalign"), "-f", "-p", "4",
         str(unsigned), str(aligned)])
    run([android_tool("zipalign"), "-c", "-p", "4", str(aligned)])
    env = {**os.environ, "RESEAM_KEYSTORE_PASSWORD": ks_pass}
    run([android_tool("apksigner"), "sign",
         "--ks", str(WORK / "keystore.p12"),
         "--ks-key-alias", KEY_ALIAS,
         "--ks-pass", "env:RESEAM_KEYSTORE_PASSWORD",
         "--key-pass", "env:RESEAM_KEYSTORE_PASSWORD",
         "--v1-signing-enabled", "false",
         "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "false",
         "--v4-signing-enabled", "false",
         "--out", str(final), str(aligned)], env=env)
    if signer_digests(final) != signer_digests(reference):
        raise RuntimeError("derived signer differs from reference APK")
    unsigned.unlink(missing_ok=True)
    aligned.unlink(missing_ok=True)


def verify_final(final, app, abis):
    run([android_tool("apksigner"), "verify", "--verbose", str(final)])
    text = badging(final)
    m = re.search(r"package: name='([^']+)'", text)
    native = re.search(r"native-code: (.+)", text)
    native_set = set(re.findall(r"'([^']+)'", native.group(1))) if native else set()
    print(final.name, m.group(1) if m else "?", sorted(native_set))
    if not m or m.group(1) != app["package"]:
        raise RuntimeError(f"{final.name}: package is not {app['package']}")
    if abis and native_set != set(abis):
        raise RuntimeError(f"{final.name}: native-code {native_set} != {abis}")


def signer_digests(apk):
    certs = subprocess.run(
        [android_tool("apksigner"), "verify", "--print-certs", str(apk)],
        capture_output=True, text=True, check=True).stdout
    return set(re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})", certs))


def derive_abi_variant(universal, final, abi, ks_pass):
    """Strip other ABIs' libs from the universal APK and re-sign.

    Keeps only lib/<abi>/, preserves each entry's compression type
    (stored native libs stay stored), strips only signature files
    (META-INF/services/* is kept), zipaligns, and signs with the
    same keystore/alias and v2 scheme as the Reseam outputs.
    """
    unsigned = WORK / f"derived-{abi}-unsigned.apk"
    aligned = WORK / f"derived-{abi}-aligned.apk"
    sig_exts = {"SF", "RSA", "DSA", "EC", "MF"}
    kept_libs = 0
    with zipfile.ZipFile(universal) as zin, \
            zipfile.ZipFile(unsigned, "w") as zout:
        for item in zin.infolist():
            name = item.filename
            if name.startswith("lib/"):
                if not name.startswith(f"lib/{abi}/"):
                    continue
                kept_libs += 1
            if (name.startswith("META-INF/") and "/" not in name[9:]
                    and name.rsplit(".", 1)[-1].upper() in sig_exts):
                continue
            info = zipfile.ZipInfo(name, date_time=item.date_time)
            info.compress_type = item.compress_type
            info.external_attr = item.external_attr
            info.create_system = item.create_system
            with zin.open(item) as f:
                zout.writestr(info, f.read())
    if not kept_libs:
        raise RuntimeError(f"universal APK has no lib/{abi}/ libraries")
    sign_derived(unsigned, aligned, final, universal, ks_pass)


if __name__ == "__main__":
    main()
