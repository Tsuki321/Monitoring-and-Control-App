"""Exercise the UI with disposable Auth accounts and simulated telemetry."""
import calendar
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

APP = "com.watermonitor.app"
APK = Path("Monitoring, Dashboard, and Control/WaterMonitor/app/build/outputs/apk/debug/app-debug.apk")
OUT = Path("chapter4-evidence")
OUT.mkdir(exist_ok=True)
PROJECT = "demo-hydrosense"
EMAIL = "chapter4@example.test"
PASSWORD = "EmulatorDemo456"
AUTH = "http://127.0.0.1:9099"
RTDB = "http://127.0.0.1:9000"
FIRESTORE = "http://127.0.0.1:8080"
RESULTS = {}
SCOPE = os.getenv("CAPTURE_SCOPE", "all")

def record(key, result):
    RESULTS[key] = result
    (OUT / "results.json").write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
    print(f"{key}: {result}", flush=True)

def request(url, method="GET", body=None, admin=False):
    if not url.startswith((AUTH + "/", RTDB + "/", FIRESTORE + "/")):
        raise ValueError("Expected a local Firebase emulator URL")
    headers = {"Content-Type": "application/json"}
    if admin:
        headers["Authorization"] = "Bearer owner"
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=25) as response:
        return json.load(response)

def db(path, method="GET", body=None):
    return request(f"{RTDB}/{path}.json?ns={PROJECT}-default-rtdb", method, body, admin=True)

def adb(*args, timeout=30):
    return subprocess.check_output(["adb", *args], timeout=timeout)

def shell(*args):
    return adb("shell", *args).decode(errors="replace")

def await_result(label, action, timeout=50):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = action()
        if result:
            return result
        time.sleep(0.65)
    raise RuntimeError(f"Timed out waiting for {label}")

def ui():
    output = shell("uiautomator", "dump", "/sdcard/ui.xml")
    if "dumped" not in output:
        return []
    xml = adb("exec-out", "cat", "/sdcard/ui.xml")
    nodes = list(ET.fromstring(xml).iter("node"))
    close = next((n for n in nodes if n.get("resource-id") == "android:id/aerr_close"), None)
    if close is not None:
        tap(close)
        return []
    return nodes

def id_is(name):
    return lambda node: node.get("resource-id") == f"{APP}:id/{name}"

def text_is(value):
    return lambda node: node.get("text", "").casefold() == value.casefold()

def text_has(value):
    return lambda node: value in node.get("text", "")

def description(value):
    return lambda node: node.get("content-desc") == value

def find(predicate, nodes):
    return next((n for n in nodes if predicate(n) and n.get("bounds") != "[0,0][0,0]"), None)

def wait_ui(label, predicate, timeout=36):
    return await_result(label, lambda: [n for n in ui() if predicate(n)], timeout)[0]

def tap(node):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    shell("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))

def click(label, predicate):
    tap(wait_ui(label, predicate))

def field(name, value):
    tap(wait_ui(name, id_is(name)))
    time.sleep(.42)
    shell("input", "text", value)
    time.sleep(.3)
    if name == "etEmail":
        current = wait_ui(name, id_is(name)).get("text", "")
        if current != value:
            if current and value.startswith(current):
                shell("input", "keyevent", "KEYCODE_MOVE_END")
                shell("input", "text", value[len(current):])
            else:
                shell("input", "keyevent", "KEYCODE_MOVE_END")
                shell("input", "keyevent", *(["KEYCODE_DEL"] * 36))
                shell("input", "text", value)
            wait_ui("complete email address", lambda n: id_is(name)(n) and n.get("text") == value)
    if re.search(r"mInputShown\s*=\s*true", shell("dumpsys", "input_method")):
        shell("input", "keyevent", "4")

def shot(name):
    png = adb("exec-out", "screencap", "-p")
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("ADB did not return a PNG")
    (OUT / f"{name}.png").write_bytes(png)

def swipe(down=True, distance=1120):
    start, end = (1710, 1710 - distance) if down else (1710 - distance, 1710)
    shell("input", "swipe", "530", str(start), "530", str(end), "580")
    time.sleep(0.28)

def scroll_to(label, predicate, max_swipes=12):
    for i in range(max_swipes + 1):
        node = find(predicate, ui())
        if node is not None:
            return node
        if i < max_swipes:
            swipe()
    raise RuntimeError(f"Could not scroll to {label}")

def fixture_value(value):
    if isinstance(value, (dict, list)):
        raise TypeError("Fixture document fields must be scalar")
    if isinstance(value, int):
        return {"integerValue": str(value)}
    return {"stringValue": value}

def archive():
    manila = ZoneInfo("Asia/Manila")
    now = datetime.now(manila)
    cutoff = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # The demo must have at least a full day after the selected month closes.
    if now - cutoff < timedelta(days=1):
        cutoff = (cutoff - timedelta(days=1)).replace(day=1)
    start = (cutoff - timedelta(days=1)).replace(day=1)
    month = start.strftime("%Y-%m")
    cutoff_ms = int(cutoff.timestamp() * 1000)
    installed = int((start - timedelta(days=3)).timestamp() * 1000)
    stages = {key: {"installedAt": installed, "revision": 0, "usage": .2, "hours": 75}
              for key in ("pumice", "pebbles", "lava_rock", "carbon", "multilayer_foam")}
    count = 4800
    records = []
    for i in range(count):
        timestamp = cutoff_ms - (count - i + 9) * 60_000
        wave = math.sin(i / 65)
        sensors = {"ph": round(7.3 + 0.22 * wave, 2), "tds": 250 + round(30 * wave),
                   "turbidity": round(10 + 2 * wave, 2), "tankLevel": 64 + round(9 * wave),
                   "tankDistanceMm": 140 + round(20 * wave), "runtimeA": i * 9, "runtimeB": i * 15,
                   "tankWarning": 0, "rainDetected": 0}
        payload = {"sample": {"id": f"fixture-{i}", "time": timestamp, "sensors": sensors}, "stages": stages}
        records.append({"id": f"sample-fixture-{i}", "month": month, "kind": "sample",
                        "time": timestamp, "payload": json.dumps(payload, separators=(",", ":")), "uploaded": True})
    database = f"projects/{PROJECT}/databases/(default)/documents"
    path = f"{database}/systems/longos/months/{month}"
    month_info = {"month": month, "monthEnd": cutoff_ms, "uploadRevision": count // 100, "lastBatch": "fixture-47"}

    def write(path, fields):
        return {"update": {"name": path, "fields": {k: fixture_value(v) for k, v in fields.items()}}}

    writes = [write(path, month_info)]
    for i in range(0, count, 100):
        fields = {"month": month, "monthEnd": cutoff_ms, "owner": "ci-fixture", "schemaVersion": 1,
                  "count": 100, "rows": json.dumps(records[i:i+100], separators=(",", ":"))}
        writes.append(write(f"{path}/uploads/fixture-{i//100}", fields))
    request(f"{FIRESTORE}/v1/{database}:commit", "POST", {"writes": writes}, admin=True)
    name = f"{calendar.month_name[start.month]} {start.year}"
    record("archive_fixture", {"month": month, "simulated_samples": count})
    return name

def verification_code():
    data = request(f"{AUTH}/emulator/v1/projects/{PROJECT}/oobCodes")
    return next((item["oobCode"] for item in data["oobCodes"] if item["email"] == EMAIL), None)

def permission_and_tour():
    for _ in range(5):
        nodes = ui()
        dismiss = find(lambda n: n.get("text", "").lower() in
                       ("not now", "maybe later", "later", "skip tour", "skip"), nodes)
        if dismiss is None:
            return
        tap(dismiss)

def now_ms():
    return int(time.time() * 1000)

def sign_in():
    field("etEmail", EMAIL)
    field("etPassword", PASSWORD)
    click("email sign-in", id_is("btnLogin"))

def provision_demo_operator():
    endpoint = f"{AUTH}/identitytoolkit.googleapis.com/v1"
    key = "?key=fake-api-key"
    account = request(f"{endpoint}/accounts:signUp{key}", "POST",
                      {"email": EMAIL, "password": PASSWORD, "returnSecureToken": True})
    request(f"{endpoint}/accounts:sendOobCode{key}", "POST",
            {"requestType": "VERIFY_EMAIL", "idToken": account["idToken"]})
    verify(await_result("fixture account verification email", verification_code))

def verify(code):
    user = request(f"{AUTH}/identitytoolkit.googleapis.com/v1/accounts:update?key=fake-api-key",
                   "POST", {"oobCode": code})
    if user.get("email") != EMAIL:
        raise RuntimeError("Firebase Auth verified a different account")

def run():
    shell("wm", "size", "1080x2160")
    shell("wm", "density", "360")
    shell("settings", "put", "system", "font_scale", "1.0")
    shell("cmd", "uimode", "night", "no")
    if "com.google.android.apps.messaging" in shell("pm", "list", "packages", "com.google.android.apps.messaging"):
        shell("pm", "disable-user", "--user", "0", "com.google.android.apps.messaging")
    adb("install", "-r", str(APK))
    db("status", "PUT", {"pumpA": 0, "pumpB": 0})
    db("control", "PUT", {"pumpA": 0, "pumpB": 0, "auto": 0})
    sensors = {"ph": 7.3, "tds": 250, "turbidity": 8.5, "tankLevel": 64,
               "tankDistanceMm": 160, "tankWarning": 0, "rainDetected": 0, "runtimeA": 1800, "runtimeB": 7200}
    db("sensors", "PUT", sensors)
    shell("am", "start", "-n", f"{APP}/.SplashActivity")

    if SCOPE in ("all", "registration"):
        click("register link", id_is("tvGoToRegister"))
        field("etUsername", "Chapter4Operator")
        field("etEmail", EMAIL)
        field("etPassword", PASSWORD)
        time.sleep(1.6)
        shot("01-registration-form")
        click("register submit", id_is("btnRegister"))
        click("registration consent", text_has("I am at least 18 years old"))
        click("consent acceptance", text_is("I Agree"))
        code = await_result("Firebase-generated verification code", verification_code)
        record("registration", "Firebase Auth emulator created the account and generated the verification email action")
        wait_ui("registration returned to Login", id_is("btnLogin"))
        shot("02-registration-return-to-login")
        sign_in()
        time.sleep(.85)
        shot("03-unverified-email-denied")
        wait_ui("unverified account remains on Login", id_is("btnLogin"))
        record("before_verification", "The test account remained on Login on the attempted sign-in before verification")
        verify(code)
        click("email sign-in after verification", id_is("btnLogin"))
    else:
        provision_demo_operator()
        if SCOPE == "analytics":
            month_name = archive()
        sign_in()
        consent = find(text_has("I am at least 18 years old"), ui())
        if consent is not None:
            tap(consent)
            click("accept terms", text_is("I Agree"))
    def dashboard_ready():
        nodes = ui()
        consent = find(text_has("I am at least 18 years old"), nodes)
        if consent is not None:
            if consent.get("checked") != "true":
                tap(consent)
            click("accept terms", text_is("I Agree"))
            return False
        dismiss = find(lambda node: node.get("text", "").casefold() in {"not now", "skip tour"}, nodes)
        if dismiss is not None:
            tap(dismiss)
            return False
        return find(id_is("dashboardFragment"), nodes) is not None

    await_result("Dashboard with dialogs dismissed", dashboard_ready, timeout=95)
    time.sleep(0.7)
    await_result("Dashboard ready for navigation", dashboard_ready, timeout=55)
    record("dashboard", "A verified Firebase operator opened the app Dashboard")
    if SCOPE in ("all", "registration"):
        shot("04-verified-dashboard")
        click("Control", id_is("controlFragment"))
        wait_ui("Intake Pump control", text_is("Intake Pump"))
        shot("05-authorized-control")
        click("Home", id_is("dashboardFragment"))
        record("after_verification", "Verified test account opened Dashboard and the Control screen")
        if SCOPE == "registration":
            return

    if SCOPE == "analytics":
        capture_analytics(month_name)
        return

    def initial_state():
        current = db("systems/longos/current")
        if not current or not current.get("sample"):
            sensors["ph"] = round(sensors["ph"] + .01, 2)
            db("sensors", "PUT", sensors)
            return None
        return current

    await_result("app recorder commissioning", initial_state)
    for leak, warning in ((1, 0), (0, 1), (0, 0)):
        db("sensors", "PATCH", {"rainDetected": leak, "tankWarning": warning})

        def alert_matches():
            alert = (db("systems/longos/current") or {}).get("alert", {})
            return alert.get("rainDetected") == leak and alert.get("tankWarning") == warning

        await_result(f"alert transition {leak}/{warning}", alert_matches)
        time.sleep(1)

    click("current month history", id_is("historyFragment"))
    spinner = scroll_to("event filter", description("Event type"))
    tap(spinner)
    click("Alerts filter", text_is("Alerts"))
    swipe(distance=610)
    wait_ui("logged leak", text_has("Leak: 1"))
    wait_ui("logged tank warning", text_has("Tank warning: 1"))
    shot("06-alert-history")
    record("alerts", "Three simulated leak/tank state changes reached the app recorder and appeared in the alert timeline")

    if SCOPE == "alerts":
        return
    click("return home", id_is("dashboardFragment"))
    tap(scroll_to("Filter Health card", id_is("cardFilterHealth")))
    wait_ui("Filter wear screen", id_is("tvOverallCondition"))
    before = db("systems/longos/current")["stages"]["pumice"]
    db("systems/longos/current/stages/pumice", "PATCH", {
        "installedAt": now_ms() - 400 * 86_400_000, "serviceAt": now_ms() - 400 * 86_400_000,
        "usage": 0.30, "hours": 260})
    scroll_to("aged Pumice installation", text_has("400 days"))
    shot("07-filter-before-replacement")
    tap(scroll_to("first Replace button", id_is("btnReplace")))
    wait_ui("replace confirmation", text_is("Replace this media?"))
    shot("07a-confirm-pumice-replacement")
    click("Mark Replaced", text_is("Mark Replaced"))
    click("preventive replacement", text_has("Preventive replacement"))
    click("save service", text_is("Save"))

    def service_committed():
        state = db("systems/longos/current")
        pumice = state["stages"]["pumice"]
        return pumice if pumice["revision"] == before["revision"] + 1 and pumice["usage"] == 0 else None

    after = await_result("replacement transaction", service_committed)
    wait_ui("new Pumice installation", text_has("Replaced today"))
    shot("08-filter-after-replacement")
    scroll_to("prediction model card", text_is("Prediction Model"))
    swipe(distance=535)
    nodes = ui()
    if find(id_is("btnResetHistory"), nodes) or not find(text_has("qualifying field records"), nodes):
        raise RuntimeError("Expected the diagnostic rows and a hidden global reset")
    shot("09-ridge-model-diagnostics")
    record("filter_maintenance", {"stage": "pumice", "before_age_days": 400, "after_age_days": 0,
                                   "after_usage": after["usage"], "after_revision": after["revision"],
                                   "global_reset_visible": False})

    click("return from filters", id_is("btnSettings"))
    click("post-maintenance history", id_is("historyFragment"))
    scroll_to("event timeline after replacement", text_is("Event timeline"))
    swipe(distance=520)
    wait_ui("recorded replacement", text_has("pumice"))
    wait_ui("earlier alert still visible", text_has("Leak: 1"))
    shot("10-history-retained-after-replacement")
    record("history_preserved", "The new maintenance record and the earlier alert were still visible together")

    if SCOPE == "maintenance":
        return
    capture_analytics(archive())

def capture_analytics(month_name):
    click("Home", id_is("dashboardFragment"))
    click("history again", id_is("historyFragment"))
    for _ in range(3):
        swipe(False)
    click("run monthly calculation", text_is("Sync completed months"))
    if "archive_fixture" in RESULTS:
        month_id = RESULTS["archive_fixture"]["month"]
        report_url = f"{FIRESTORE}/v1/projects/{PROJECT}/databases/(default)/documents/systems/longos/months/{month_id}/reports/official"
        def report_ready():
            try:
                return request(report_url, admin=True)
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                return None
        try:
            await_result("official Firestore report", report_ready, timeout=35)
        except RuntimeError:
            print("Proceeding to capture the monthly history before report publication", flush=True)
    tap(scroll_to("month selector", lambda n: n.get("class") == "android.widget.Spinner" and not n.get("content-desc"), max_swipes=3))
    click("closed demo month", text_is(month_name))
    wait_ui("closed-month sample count", text_has("4800"), timeout=95)
    shot("11-monthly-log-summary")
    record("analytics", "The history screen displayed the completed month with all 4800 simulated minute records")
    scroll_to("history chart", text_is("Sensor trends"))
    swipe(distance=370)
    shot("12-monthly-water-quality-chart")
    scroll_to("official estimates", text_is("Official monthly estimate"))
    swipe(distance=460)
    scroll_to("calculated service date", text_has("Estimated replacement:"), max_swipes=3)
    record("official_report", "Android computed and displayed baseline service dates from the fixture")
    shot("13-official-monthly-estimates")

if __name__ == "__main__":
    try:
        run()
    except Exception:
        shot("debug-last-screen")
        (OUT / "debug-ui.txt").write_text(
            "\n".join(f"{n.get('resource-id')} {n.get('text')[:250]} {n.get('content-desc')}" for n in ui()),
            encoding="utf-8")
        (OUT / "debug-logcat.txt").write_bytes(adb("logcat", "-d", "-t", "3000"))
        raise
