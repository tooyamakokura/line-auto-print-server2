import os
import hmac
import hashlib
import base64
import threading
import time
import requests
from flask import Flask, request, abort, jsonify
from datetime import datetime

app = Flask(__name__)

# ===== 設定 =====
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
API_KEY = os.environ.get("API_KEY", "changeme")
RENDER_URL = os.environ.get("RENDER_URL", "")  # 例: https://line-auto-print-server2.onrender.com
# ================

# 画像キュー（メモリ上に一時保存）
image_queue = []


def keep_alive():
    """14分ごとに自分自身にpingを送りスリープを防ぐ"""
    while True:
        time.sleep(10 * 60)  # 10分待機
        if RENDER_URL:
            try:
                requests.get(f"{RENDER_URL}/ping", timeout=10)
                print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Ping送信")
            except Exception as e:
                print(f"[WARN] Ping失敗: {e}")


# バックグラウンドでkeep_aliveを起動
threading.Thread(target=keep_alive, daemon=True).start()


def verify_signature(body: bytes, signature: str) -> bool:
    """LINE署名検証"""
    hash = hmac.new(LINE_CHANNEL_SECRET.encode("utf-8"), body, hashlib.sha256).digest()
    expected = base64.b64encode(hash).decode("utf-8")
    return hmac.compare_digest(expected, signature)


@app.route("/webhook", methods=["POST"])
def webhook():
    """LINEからのWebhookを受信"""
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data()

    if not verify_signature(body, signature):
        abort(400)

    events = request.json.get("events", [])
    for event in events:
        if event.get("type") == "message" and event["message"].get("type") == "image":
            message_id = event["message"]["id"]
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # LINE APIから画像を取得
            try:
                headers = {"Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}"}
                res = requests.get(
                    f"https://api-data.line.me/v2/bot/message/{message_id}/content",
                    headers=headers
                )
                if res.status_code == 200:
                    image_data = base64.b64encode(res.content).decode("utf-8")
                    image_queue.append({
                        "id": message_id,
                        "timestamp": timestamp,
                        "data": image_data
                    })
                    print(f"[{timestamp}] 画像キューに追加: {message_id}")
            except Exception as e:
                print(f"[ERROR] 画像取得失敗: {e}")

    return "OK", 200


@app.route("/poll", methods=["GET"])
def poll():
    """ローカルPCが画像キューを取得するエンドポイント"""
    if request.headers.get("X-API-Key") != API_KEY:
        abort(403)

    if not image_queue:
        return jsonify([])

    # キューを全て返して空にする
    items = image_queue.copy()
    image_queue.clear()
    return jsonify(items)


@app.route("/ping", methods=["GET"])
def ping():
    return "pong", 200


@app.route("/", methods=["GET"])
def index():
    return "LINE Auto Print Server Running", 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
