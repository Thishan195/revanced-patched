#!/usr/bin/env python3
"""Weekly ReVanced Extended (anddea) YouTube patch builder.

Checks anddea/revanced-patches latest release, compares with
logs/patch-log.json, and if new: downloads a compatible original
YouTube APK (apkeep/APKPure mirror), VERIFIES it is Google-signed
(pinned cert digests, package + version checked, rejected on
mismatch), patches it with the Reseam CLI version matching the
bundle's engine (GmsCore support, package com.thishan.youtube),
and produces universal / arm64-v8a / armeabi-v7a / x86 / x86_64
APKs signed with our keystore. The x86 variants (Chromebook / PC
Android emulator) are derived from the universal APK by stripping
the other ABIs' native libraries and re-signing with the same key:
Reseam native-code patches only edit ARM libraries and fail when
patching for a non-ARM device ABI, while the universal build
already carries the x86/x86_64 libraries.

Outputs (when a build happens):
  dist/youtube-<yt>-rvx-<patch>-{universal,arm64-v8a,armeabi-v7a,x86,x86_64}.apk
  build-info.json {patch_version, youtube_version, release_tag, assets}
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
GMS_PATCH = "app.morphe.patches.youtube.utils.gms.gmsCoreSupportPatch"
PACKAGE = "com.thishan.youtube"
VARIANTS = [("universal", None), ("arm64-v8a", "arm64-v8a"),
            ("armeabi-v7a", "armeabi-v7a")]
# Derived from the universal APK (strip + re-sign), not Reseam --abi:
# native-code patches fail for non-ARM device ABIs. See docstring.
DERIVED_VARIANTS = [("x86", "x86"), ("x86_64", "x86_64")]
KEY_ALIAS = "revanced"
# Pinned Google signing certs for com.google.android.youtube
# (cert rotation: minSdk>=33 and older). Verified 2026-12-16 on
# 21.13.164 and 20.21.37 originals. Reject anything else.
GOOGLE_CERT_SHA256 = {
    "5aad2bee6db95d17e05a08d7d1e64c10a1511879154483916b6ae6c7fd9cb0c6",
    "3d7a1223019aa39d9ea0e3436ab7c0896bfb4fb679f4de5fe7c23f326c8f994a",
}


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
    if done and done[-1]["patch_version"] == patch_version and not force:
        print(f"Already built patch {patch_version}; skipping.")
        set_output(skip="true", patch_version=patch_version)
        return

    fetch(assets["patches.json"], WORK / "patches.json")
    index = json.loads((WORK / "patches.json").read_text())
    public_key = index["bundle"]["public_key"]
    bundle_url = assets.get("rvx-patches.reseam") or index["releases"][0]["download_url"]
    fetch(bundle_url, WORK / "rvx-patches.reseam")

    yt_versions = []
    for p in index["releases"][0]["patches"]:
        if p["id"] == GMS_PATCH:
            for pkg in p["compatibility"]["packages"]:
                if pkg["package"] == "com.google.android.youtube":
                    yt_versions = pkg["versions"]
    if not yt_versions:
        raise RuntimeError("No YouTube versions in patches.json")
    print("Compatible YouTube versions:", yt_versions)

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

    errors = []
    for yt in yt_versions:
        try:
            build_variant_set(yt, patch_version, public_key, ks_pass)
        except Exception as e:  # try next compatible YouTube version
            print(f"::warning::YouTube {yt} failed: {e}")
            errors.append(f"{yt}: {e}")
            for f in DIST.glob("*.apk"):
                f.unlink()
            continue
        tag = f"youtube-{yt}-rvx-{patch_version}"
        info = {"patch_version": patch_version, "youtube_version": yt,
                "release_tag": tag,
                "assets": sorted(p.name for p in DIST.glob("*.apk"))}
        (ROOT / "build-info.json").write_text(json.dumps(info, indent=2))
        set_output(skip="false", **{k: v for k, v in info.items()
                                     if k != "assets"})
        print("BUILD OK", info)
        return
    raise RuntimeError("All YouTube versions failed: " + " | ".join(errors))


def verify_original(apk, yt):
    """Reject unless package/version match and signer is pinned Google."""
    badging = subprocess.run(
        [android_tool("aapt"), "dump", "badging", str(apk)],
        capture_output=True, text=True, check=True).stdout
    m = re.search(r"package: name='([^']+)' versionCode='(\d+)' "
                  r"versionName='([^']+)'", badging)
    if not m or m.group(1) != "com.google.android.youtube" or m.group(3) != yt:
        raise RuntimeError(f"Original APK identity mismatch: {m.groups() if m else badging[:200]}")
    certs = subprocess.run(
        [android_tool("apksigner"), "verify", "--print-certs", str(apk)],
        capture_output=True, text=True, check=True).stdout
    digests = set(re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})", certs))
    # Source-stamp signer is also Google but not the app signer; the
    # app signer digests must intersect the pinned set.
    if not (digests & GOOGLE_CERT_SHA256):
        raise RuntimeError(f"Signer is not pinned Google cert: {digests}")
    print(f"Verified original Google-signed YouTube {yt}, certs={digests}")


def build_variant_set(yt, patch_version, public_key, ks_pass):
    dl = WORK / f"dl-{yt}"
    if dl.exists():
        shutil.rmtree(dl)
    dl.mkdir()
    print(f"Downloading original YouTube {yt} via apkeep (APKPure mirror)")
    run([str(WORK / "apkeep"), "-a", f"com.google.android.youtube@{yt}",
         "-d", "apk-pure", "-o", "acknowledge_dangers=true", str(dl)])
    files = [p for p in dl.iterdir() if p.suffix in (".apk", ".xapk")]
    if len(files) != 1:
        raise RuntimeError(f"apkeep produced {files}, expected one file")
    src = files[0]
    if src.suffix == ".xapk":
        raise RuntimeError("apkeep produced XAPK bundle; single APK expected")
    verify_original(src, yt)

    for label, abi in VARIANTS:
        final = DIST / f"youtube-{yt}-rvx-{patch_version}-{label}.apk"
        cmd = [str(WORK / "reseam"), "patch",
               "--bundle", str(WORK / "rvx-patches.reseam"),
               "--trust", public_key,
               "--keystore", str(WORK / "keystore.p12"),
               "--preset", "recommended",
               "--enable", GMS_PATCH,
               "--option", f"{GMS_PATCH}.packageNameYouTube={PACKAGE}",
               "--output", str(final)]
        if abi:
            cmd += ["--abi", abi]
        cmd.append(str(src))
        env = {**os.environ, "RESEAM_KEYSTORE_PASSWORD": ks_pass}
        run(cmd, env=env)
        verify_final(final, label, abi)

    universal = DIST / f"youtube-{yt}-rvx-{patch_version}-universal.apk"
    for label, abi in DERIVED_VARIANTS:
        final = DIST / f"youtube-{yt}-rvx-{patch_version}-{label}.apk"
        derive_abi_variant(universal, final, abi, ks_pass)
        verify_final(final, label, abi)


def verify_final(final, label, abi):
    run([android_tool("apksigner"), "verify", "--verbose", str(final)])
    badging = subprocess.run(
        [android_tool("aapt"), "dump", "badging", str(final)],
        capture_output=True, text=True, check=True).stdout
    m = re.search(r"package: name='([^']+)'", badging)
    native = re.search(r"native-code: (.+)", badging)
    print(label, m.group(1) if m else "?", native.group(1) if native else "")
    if not m or m.group(1) != PACKAGE:
        raise RuntimeError(f"{label}: package is not {PACKAGE}")
    if abi and (not native or native.group(1).strip() != f"'{abi}'"):
        raise RuntimeError(f"{label}: native-code is not only {abi}")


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
    if signer_digests(final) != signer_digests(universal):
        raise RuntimeError(f"{abi}: signer differs from universal APK")
    unsigned.unlink(missing_ok=True)
    aligned.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
