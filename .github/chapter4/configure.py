"""Replace Firebase endpoints in the disposable CI checkout before assembling."""
import json
from pathlib import Path

app = Path("Monitoring, Dashboard, and Control/WaterMonitor/app")
java = app / "src/main/java/com/watermonitor/app"
demo = "demo-hydrosense"
app_id = "com.watermonitor.app"

(app / "google-services.json").write_text(json.dumps({
    "project_info": {
        "project_number": "123456789012",
        "project_id": demo,
        "storage_bucket": f"{demo}.appspot.com",
        "firebase_url": f"https://{demo}-default-rtdb.firebaseio.com",
    },
    "client": [{
        "client_info": {
            "mobilesdk_app_id": "1:123456789012:android:0123456789abcdef",
            "android_client_info": {"package_name": app_id},
        },
        "oauth_client": [{
            "client_id": "123456789012-demo.apps.googleusercontent.com",
            "client_type": 3,
        }],
        "api_key": [{"current_key": "fake-api-key-for-local-testing"}],
    }],
    "configuration_version": "1",
}), encoding="utf-8")

def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise RuntimeError(f"Expected one matching insertion point in {path}")
    path.write_text(text.replace(old, new), encoding="utf-8")

replace(app / "src/main/AndroidManifest.xml", 'android:name=".HydroSenseApp"',
        'android:name=".HydroSenseApp" android:usesCleartextTraffic="true"')
replace(java / "HydroSenseApp.kt", "        super.onCreate()", """        super.onCreate()
        com.google.firebase.auth.FirebaseAuth.getInstance().useEmulator("10.0.2.2", 9099)
        com.google.firebase.firestore.FirebaseFirestore.getInstance().useEmulator("10.0.2.2", 8080)""")
repository = java / "data/repository/FirebaseRealtimeSensorRepository.kt"
replace(repository, '"https://database-for-hydrosense-default-rtdb.asia-southeast1.firebasedatabase.app"',
        '"https://demo-hydrosense-default-rtdb.firebaseio.com"')
replace(repository, "FirebaseDatabase.getInstance(DATABASE_URL).apply {",
        'FirebaseDatabase.getInstance(DATABASE_URL).apply {\n            useEmulator("10.0.2.2", 9000)')
replace(java / "data/history/HistoryRepository.kt",
        '"https://database-for-hydrosense-default-rtdb.asia-southeast1.firebasedatabase.app"',
        '"https://demo-hydrosense-default-rtdb.firebaseio.com"')

config = Path("backend/emulators.json")
data = json.loads(config.read_text())
data["emulators"]["auth"] = {"port": 9099}
config.write_text(json.dumps(data), encoding="utf-8")
