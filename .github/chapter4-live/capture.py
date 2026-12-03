"""Capture the released app's response for the supplied live test account."""
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "com.watermonitor.app"
EMAIL = "chapter4@example.test"
PROOF = Path(os.environ["RUNNER_TEMP"]) / "chapter4-live-proof"
PROMPT = "please verify your email before logging in"

def adb(*args):
    result = subprocess.run(["adb", *args], capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError("Android emulator command failed")
    return result.stdout

def shell(*args):
    return adb("shell", *args).decode("utf-8", errors="replace")

def find(resource, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        status = shell("uiautomator", "dump", "/sdcard/chapter4-window.xml")
        if "dumped" in status:
            xml = adb("exec-out", "cat", "/sdcard/chapter4-window.xml")
            nodes = list(ET.fromstring(xml).iter("node"))
            close_error = next((node for node in nodes
                                if node.get("resource-id") == "android:id/aerr_close"), None)
            if close_error is not None:
                tap(close_error)
                continue
            for node in nodes:
                if node.get("resource-id") == f"{PACKAGE}:id/{resource}":
                    return node
        time.sleep(.35)
    raise RuntimeError(f"Could not locate {resource}")

def tap(node):
    left, top, right, bottom = map(int, re.findall(r"\d+", node.get("bounds", "")))
    shell("input", "tap", str((left + right) // 2), str((top + bottom) // 2))

def keyboard_back():
    if re.search(r"mInputShown\s*=\s*true", shell("dumpsys", "input_method")):
        shell("input", "keyevent", "KEYCODE_BACK")

def enter_email(field):
    tap(field)
    time.sleep(.55)
    shell("input", "text", EMAIL)
    current = find("etEmail").get("text", "")
    if current != EMAIL:
        if not current or not EMAIL.startswith(current):
            raise RuntimeError("Could not confirm the test address")
        shell("input", "keyevent", "KEYCODE_MOVE_END")
        shell("input", "text", EMAIL[len(current):])
        if find("etEmail").get("text") != EMAIL:
            raise RuntimeError("Could not confirm the completed test address")
    keyboard_back()

def capture_prompt(password):
    tap(find("btnLogin"))
    frames = []
    for _ in range(17):
        png = adb("exec-out", "screencap", "-p")
        if png.startswith(b"\x89PNG\r\n\x1a\n"):
            frames.append(png)
        time.sleep(.25)
    for frame in frames:
        ocr = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"], input=frame,
                             capture_output=True, timeout=20)
        words = " ".join(ocr.stdout.decode(errors="replace").casefold().split())
        if PROMPT in words and password.casefold() not in words:
            (PROOF / "live-app-email-verification-required.png").write_bytes(frame)
            return True
    return False

def launch():
    # The app's splash transition uses the animation end callback to open Login.
    shell("settings", "put", "global", "animator_duration_scale", "1.0")
    for attempt in range(2):
        shell("input", "keyevent", "KEYCODE_WAKEUP")
        shell("wm", "dismiss-keyguard")
        shell("am", "force-stop", PACKAGE)
        shell("am", "start", "-W", "-a", "android.intent.action.MAIN",
              "-c", "android.intent.category.LAUNCHER", "-n", f"{PACKAGE}/.SplashActivity")
        try:
            return find("etEmail", seconds=25)
        except RuntimeError:
            if attempt == 1:
                raise
    raise RuntimeError("Could not start the app")

def main():
    password = os.environ.pop("HYDROSENSE_CHAPTER4_TEST_PASSWORD", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]+", password):
        raise RuntimeError("The test password must be supplied as an Actions environment secret")
    PROOF.mkdir(exist_ok=True)
    shell("wm", "size", "1080x2160")
    shell("wm", "density", "360")
    shell("settings", "put", "system", "show_password", "0")
    shell("cmd", "uimode", "night", "no")
    if "com.google.android.apps.messaging" in shell("pm", "list", "packages", "com.google.android.apps.messaging"):
        shell("pm", "disable-user", "--user", "0", "com.google.android.apps.messaging")
    adb("install", os.environ["HYDROSENSE_APK"])
    try:
        email_field = launch()
    except RuntimeError:
        (PROOF / "startup-diagnostic.png").write_bytes(adb("exec-out", "screencap", "-p"))
        active = shell("dumpsys", "activity", "activities")
        for line in active.splitlines():
            if "ResumedActivity:" in line:
                print(line.strip())
        failure = adb("logcat", "-d", "-s", "AndroidRuntime:E").decode(errors="replace")
        print("\n".join(failure.splitlines()[-24:]))
        raise
    enter_email(email_field)
    tap(find("etPassword"))
    time.sleep(.55)
    shell("input", "text", password)
    keyboard_back()

    seen = capture_prompt(password)
    result = {
        "app_version": "1.2.10",
        "firebase_project": "database-for-hydrosense",
        "account": EMAIL,
        "app_sign_in": "verification_required" if seen else "expected_prompt_not_captured",
        "github_actions_run": os.environ["GITHUB_RUN_ID"],
    }
    (PROOF / "live-app-sign-in.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if not seen:
        raise RuntimeError("The expected verification prompt was not captured")
    print("The live Firebase app displayed the email verification prompt.")

if __name__ == "__main__":
    main()
