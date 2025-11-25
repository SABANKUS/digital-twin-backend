import os
import random
import time
import json
import paho.mqtt.client as mqtt
import requests

# --- anomalies support ---
ANOMALY_FILE = "/tmp/anomalies.json"

def read_anomalies():
    """ /tmp/anomalies.json varsa oku; süresi bittiyse temizle. """
    try:
        with open(ANOMALY_FILE) as f:
            cfg = json.load(f)
        exp = cfg.get("_expires_at")
        if exp and time.time() > exp:
            try:
                os.remove(ANOMALY_FILE)
            except FileNotFoundError:
                pass
            return {}
        return cfg or {}
    except FileNotFoundError:
        return {}
    except Exception:
        return {}

def apply_anomaly(name, value, anomalies):
    """
    name: 'temperature' | 'humidity' | 'vibration'
    JSON örn:
    {"LEGACY":{"temperature":{"mode":"spike","range":[45,55]}}}
    """
    grp  = anomalies.get("LEGACY") or anomalies.get("legacy") or {}
    rule = grp.get(name)
    if not rule:
        return value

    mode = (rule.get("mode") or "spike").lower()
    rng  = rule.get("range") or []
    lo, hi = (rng + [None, None])[:2]
    lo = float(lo) if lo is not None else None
    hi = float(hi) if hi is not None else None

    if mode == "force" and lo is not None:
        # Tam değere sabitle
        return lo

    elif mode == "spike":
        # Üst banda fırlat (yoksa 1.5x)
        return hi if hi is not None else (value * 1.5)

    elif mode == "dip":
        # Alt banda indir (yoksa 0.5x)
        return lo if lo is not None else (value * 0.5)

    elif mode == "drift":
        # Yavaş kaydır; hi varsa üst limite çarpar
        return (value * 1.05) if (hi is None or value < hi) else hi

    elif mode == "spike_random":
        # Verilen aralıkta rastgele üret; aralık yoksa 1.2x–1.8x rasgele
        if lo is not None and hi is not None and hi > lo:
            return round(random.uniform(lo, hi), 2)
        import random as _r
        return round(value * _r.uniform(1.2, 1.8), 2)

    # Tanınmayan modlarda hiçbir şey yapma
    return value

# --- /anomalies support ---

BROKER = "127.0.0.1"
PORT   = 1883
API_URL = "http://127.0.0.1:5000/sensor"

client = mqtt.Client()
client.connect(BROKER, PORT)

try:
    while True:
        # Normal rastgele üretim
        data = {
            "temperature": round(random.uniform(18.0, 30.0), 2),
            "vibration":   round(random.uniform(0.1, 5.0), 2),
            "humidity":    round(random.uniform(30.0, 70.0), 2)
        }

        # Varsa anomali uygula (yalnızca LEGACY alanlarına)
        anoms = read_anomalies()
        data["temperature"] = apply_anomaly("temperature", data["temperature"], anoms)
        data["humidity"]    = apply_anomaly("humidity",    data["humidity"],    anoms)
        data["vibration"]   = apply_anomaly("vibration",   data["vibration"],   anoms)

        payload = json.dumps(data)

        # 1) MQTT publish
        client.publish("digital-twin/sensor", payload)

        # 2) HTTP POST to REST API
        try:
            resp = requests.post(API_URL, json=data, timeout=1)
            if resp.status_code != 201:
                print("API hata:", resp.status_code, resp.text)
        except Exception as e:
            print("API bağlantı hatası:", e)

        print(f"Published & Posted: {payload}")
        time.sleep(2)

except KeyboardInterrupt:
    print("Simulation stopped.")
    client.disconnect()
