from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from datetime import datetime
import os, json, time

app = Flask(__name__)
CORS(app)  # Tüm kaynaklara CORS izni

# SQLite veritabanı ayarı (aynı klasörde sensor.db dosyası oluşturur)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///sensor.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Anomali tetikleme dosyası (sensor_sim.py burayı okuyacak)
ANOMALY_FILE = "/tmp/anomalies.json"

# -----------------------------
# MODELLER
# -----------------------------
class SensorData(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.now, nullable=False)
    temperature = db.Column(db.Float, nullable=False)
    vibration = db.Column(db.Float, nullable=False)
    humidity = db.Column(db.Float, nullable=False)

# -----------------------------
# HELPER: anomalies okuma
# -----------------------------
def _read_anomalies():
    try:
        with open(ANOMALY_FILE) as f:
            cfg = json.load(f)
        # süresi dolmuşsa temizle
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
        # bozuk dosya vs. durumlarında sessizce boş dön
        return {}

# -----------------------------
# SENSOR UÇLARI
# -----------------------------
@app.route("/sensor", methods=["POST", "OPTIONS"])
def post_sensor():
    """
    Sensör verisini alır (JSON) ve veritabanına kaydeder.
    Örnek payload:
    { "temperature": 23.5, "vibration": 1.2, "humidity": 54.3 }
    """
    data = request.get_json(force=True)
    sensor = SensorData(
        temperature=data.get("temperature"),
        vibration=data.get("vibration"),
        humidity=data.get("humidity")
    )
    db.session.add(sensor)
    db.session.commit()
    return jsonify({"status": "ok", "id": sensor.id}), 201

@app.route("/sensor", methods=["GET"])
@app.route("/sensor/latest", methods=["GET"])
def get_latest():
    """
    Son eklenen sensör verilerini döner.
    ?limit= param ile kayıt sayısı (default 10).
    """
    limit = int(request.args.get("limit", 10))
    records = SensorData.query.order_by(SensorData.id.desc()).limit(limit).all()
    result = [
        {
            "id": r.id,
            "timestamp": r.timestamp.isoformat(),
            "temperature": r.temperature,
            "vibration": r.vibration,
            "humidity": r.humidity
        }
        for r in records
    ]
    return jsonify(result)

# -----------------------------
# ANOMALİ UÇLARI
# -----------------------------
@app.post("/anomalies")
def set_anomalies():
    """
    UI'dan anomali tetiklemek için.
    Örnek body:
    {
      "LEGACY": { "temperature": { "mode": "spike", "range": [45, 55] } },
      "_ttl_minutes": 1
    }
    sensor_sim.py her döngüde /tmp/anomalies.json dosyasını okuyup
    ilgili sinyalleri belirtilen süre boyunca band dışına çeker.
    """
    cfg = request.get_json(force=True) or {}
    ttl = cfg.pop("_ttl_minutes", None)
    if ttl:
        cfg["_expires_at"] = time.time() + int(ttl) * 60
    with open(ANOMALY_FILE, "w") as f:
        json.dump(cfg, f)
    return jsonify({"ok": True}), 200

@app.get("/anomalies")
def get_anomalies():
    """Aktif anomali konfigürasyonunu döner (yoksa {})."""
    return jsonify(_read_anomalies()), 200

@app.delete("/anomalies")
def clear_anomalies():
    """Aktif anomali tetiklerini temizler (dosyayı siler)."""
    try:
        os.remove(ANOMALY_FILE)
    except FileNotFoundError:
        pass
    return jsonify({"ok": True}), 200

# -----------------------------
# MAIN
# -----------------------------
if __name__ == "__main__":
    # İlk çalıştırmada tabloyu oluştur
    with app.app_context():
        db.create_all()
    # Tüm arayüzlerden erişim için
    app.run(debug=True, host="0.0.0.0", port=5000)
