from flask import Flask, request, redirect, url_for, render_template_string, send_file, flash
import pandas as pd
import io
import os
from datetime import datetime
import threading, webbrowser

# Import lớp đã có trong file gốc
# Đặt app.py cùng thư mục với nhap_symbol.py
from nhap_symbol import BinanceDataCollector

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")

# Các timeframe phổ biến của Binance (klines)
TIMEFRAME_OPTIONS = [
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M"
]

# Map timeframe -> period hợp lệ cho Long/Short Ratio API
RATIO_PERIOD_MAP = {
    "1m": "5m",
    "3m": "5m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "6h": "6h",
    "8h": "12h",
    "12h": "12h",
    "1d": "1d",
    "3d": "1d",
    "1w": "1d",
    "1M": "1d",
}

def ratio_period(tf: str) -> str:
    return RATIO_PERIOD_MAP.get(tf, "1h")

# Bộ nhớ tạm cho kết quả để tải CSV (key = (symbol, tf, months))
CACHE = {}

TPL = r"""
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Binance Data UI</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
  <style>
    :root{
      --bg:#0b1220; --card:#111827; --border:#1f2937; --muted:#9aa4b2; --ink:#e4e7ec;
      --input:#0f172a; --input-border:#243244; --primary:#2563eb;
      --zalo:#0068ff; --tiktok:#ff0050; --telegram:#229ed9; --facebook:#1877f2;
    }
    *{box-sizing:border-box}
    body{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:0;padding:24px;background:var(--bg);color:var(--ink)}
    .container{max-width:1100px;margin:0 auto}
    .card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:20px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
    h1{font-size:22px;margin:0 0 6px}
    .muted{color:var(--muted);font-size:13px}
    .header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;margin-bottom:10px}
    .author-badge{display:inline-flex;align-items:center;gap:8px;padding:6px 10px;border-radius:999px;background:rgba(36,50,68,.35);border:1px solid var(--input-border);font-size:12px;color:#c9d4e0}
    .author-dot{width:8px;height:8px;border-radius:50%;background:linear-gradient(135deg,#34d399,#06b6d4)}
    .social{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    .chip{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border-radius:10px;background:var(--input);border:1px solid var(--input-border);color:var(--ink);text-decoration:none;font-weight:600;font-size:13px;transition:transform .12s ease, filter .12s ease, border-color .12s ease}
    .chip:hover{filter:brightness(1.15);transform:translateY(-1px)}
    .chip svg{width:16px;height:16px;display:block}
    .chip.zalo{border-color:var(--zalo)}
    .chip.tiktok{border-color:var(--tiktok)}
    .chip.telegram{border-color:var(--telegram)}
    .chip.facebook{border-color:var(--facebook)}
    .note{margin-top:4px}
    form{display:grid;gap:14px;grid-template-columns:repeat(12,1fr);align-items:end;margin-top:8px}
    label{font-size:13px;color:var(--muted);display:block;margin-bottom:6px}
    input,select{width:100%;padding:10px 12px;border-radius:10px;background:var(--input);border:1px solid var(--input-border);color:var(--ink)}
    button{padding:10px 14px;border:none;border-radius:10px;background:var(--primary);color:white;font-weight:600;cursor:pointer}
    button:hover{filter:brightness(1.1)}
    .col-4{grid-column:span 4}
    .col-3{grid-column:span 3}
    .col-2{grid-column:span 2}
    .col-12{grid-column:span 12}
    .mt{margin-top:16px}
    .table-wrap{overflow:auto;border-radius:12px;border:1px solid var(--input-border)}
    table{width:100%;border-collapse:collapse;min-width:800px}
    th,td{padding:8px 10px;border-bottom:1px solid var(--input-border);font-size:13px}
    th{background:var(--bg);position:sticky;top:0}
    .flash{background:#1f2937;border-left:4px solid #f59e0b;padding:10px 12px;border-radius:8px;margin-bottom:12px}
    a.btn{display:inline-block;margin-right:8px;text-decoration:none}
    /* nhỏ màn hình */
    @media (max-width:700px){
      .col-4,.col-3,.col-2{grid-column:span 12}
      .social{width:100%}
    }
  </style>
</head>
<body>
  <div class="container">
    <div class="card">
      <!-- Header + tác giả + liên hệ -->
      <div class="header">
        <div>
          <h1>Binance Data UI</h1>
          <span class="author-badge">
            <span class="author-dot" aria-hidden="true"></span>
            Tác giả: <strong>Namtrader 15</strong>
          </span>
        </div>
        <div>
          <div class="social" aria-label="Liên hệ tôi qua">
            <span class="muted">Liên hệ:</span>
            <!-- Điền link thật của bạn vào thuộc tính href -->
            <a class="chip zalo" href="#" target="_blank" rel="noopener" aria-label="Zalo của tôi">
              <!-- chat bubble -->
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 12a8.5 8.5 0 1 1-3.3-6.7L21 4l-1.3 3.3A8.4 8.4 0 0 1 21 12z"/>
                <path d="M8 13h5M8 9h8"/>
              </svg>
              Zalo
            </a>
            <a class="chip tiktok" href="#" target="_blank" rel="noopener" aria-label="TikTok của tôi">
              <!-- nốt nhạc -->
              <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M14 3v8.2a4.8 4.8 0 1 1-2-3.9V3h2c.7 1.9 2.4 3.4 4.4 3.8V9c-1.7-.2-3.2-.9-4.4-2V14a5.8 5.8 0 1 1-2-4.4V3h2z"/>
              </svg>
              TikTok
            </a>
            <a class="chip telegram" href="#" target="_blank" rel="noopener" aria-label="Telegram của tôi">
              <!-- paper plane -->
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M22 2L11 13"/>
                <path d="M22 2l-7 20-4-9-9-4 20-7z"/>
              </svg>
              Telegram
            </a>
            <a class="chip facebook" href="#" target="_blank" rel="noopener" aria-label="Facebook của tôi">
              <!-- f -->
              <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M13.5 21v-7h2.3l.4-3h-2.7V9.2c0-.9.3-1.5 1.6-1.5h1.2V5.1c-.6-.1-1.4-.1-2.3-.1-2.2 0-3.6 1.3-3.6 3.7V11H8.1v3h2.3v7h3.1z"/>
              </svg>
              Facebook
            </a>
          </div>
          <p class="muted note">* Nhớ cho tôi một <strong>follow TikTok</strong> nhé! ❤️</p>
        </div>
      </div>

      <p class="muted">Nhập <strong>symbol</strong> (VD: <code>BTCUSDT</code>) và chọn <strong>timeframe</strong> để tải OHLCV, tính chỉ báo (RSI, MACD, VWAP, Parabolic SAR), Long/Short Ratio và Funding Rate, sau đó tải về CSV.</p>

      {% with messages = get_flashed_messages() %}
        {% if messages %}
          {% for m in messages %}
            <div class="flash">{{ m }}</div>
          {% endfor %}
        {% endif %}
      {% endwith %}

      <form method="post" action="{{ url_for('fetch') }}">
        <div class="col-4">
          <label for="symbol">Symbol</label>
          <input id="symbol" name="symbol" value="{{ symbol or '' }}" placeholder="BTCUSDT" required />
        </div>
        <div class="col-3">
          <label for="timeframe">Timeframe</label>
          <select id="timeframe" name="timeframe">
            {% for tf in timeframe_options %}
              <option value="{{ tf }}" {% if timeframe==tf %}selected{% endif %}>{{ tf }}</option>
            {% endfor %}
          </select>
        </div>
        <div class="col-3">
          <label for="months_back">Số tháng lấy dữ liệu</label>
          <input id="months_back" name="months_back" type="number" min="1" max="24" value="{{ months_back or 6 }}" />
        </div>
        <div class="col-2">
          <button type="submit">Lấy dữ liệu</button>
        </div>
        <div class="col-12 muted">
          <small>Lưu ý: Một số API Futures (Long/Short Ratio, Funding) dùng period riêng. Ứng dụng sẽ tự map theo timeframe gần nhất.</small>
        </div>
      </form>

      {% if df_head is not none %}
        <div class="mt">
          <a href="{{ url_for('download', symbol=symbol, timeframe=timeframe, months_back=months_back) }}" class="btn">
            <button>Tải CSV</button>
          </a>
          <span class="muted">Tập dữ liệu có {{ total_rows }} dòng • Cập nhật lúc {{ now_str }}</span>
        </div>

        <div class="table-wrap mt">
          {{ df_head|safe }}
        </div>
      {% endif %}

    </div>
  </div>
</body>
</html>
"""

@app.get("/")
def index():
    return render_template_string(
        TPL,
        timeframe_options=TIMEFRAME_OPTIONS,
        timeframe="1h",
        symbol="",
        months_back=6,
        df_head=None,
        total_rows=0,
        now_str=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )

@app.post("/fetch")
def fetch():
    symbol = request.form.get("symbol", "").strip().upper()
    timeframe = request.form.get("timeframe", "1h").strip()
    months_back = request.form.get("months_back", "6").strip()
    try:
        months_back = int(months_back)
    except ValueError:
        months_back = 6

    if not symbol:
        flash("Vui lòng nhập symbol hợp lệ.")
        return redirect(url_for("index"))

    # Lấy API key từ ENV
    api_key = os.getenv('BINANCE_API_KEY', '')
    api_secret = os.getenv('BINANCE_API_SECRET', '')

    # Khởi tạo collector từ file gốc
    collector = BinanceDataCollector(api_key, api_secret, symbol)

    # Thu thập dữ liệu
    ohlcv = collector.fetch_ohlcv(symbol, interval=timeframe, months_back=months_back)
    if ohlcv is None or ohlcv.empty:
        flash("Không có dữ liệu OHLCV. Kiểm tra symbol/timeframe hoặc API hạn chế.")
        return redirect(url_for("index"))

    # Funding rate
    try:
        funding = collector.get_funding_rate(symbol)
        if funding is not None and not funding.empty:
            ohlcv = pd.merge(ohlcv, funding, on='timestamp', how='left')
    except Exception:
        pass

    # Chỉ báo kỹ thuật
    try:
        ohlcv = collector.calculate_indicators(ohlcv)
    except Exception:
        pass

    # Long/Short ratio (map period phù hợp)
    try:
        ratio_df = collector.get_long_short_ratio(symbol=symbol, interval=ratio_period(timeframe))
        if ratio_df is not None and not ratio_df.empty:
            ohlcv = pd.merge(ohlcv, ratio_df, on='timestamp', how='left')
    except Exception:
        pass

    # Lưu vào cache để tải CSV
    key = (symbol, timeframe, months_back)
    CACHE[key] = ohlcv

    # Hiển thị 200 dòng đầu để nhẹ UI
    df_preview = ohlcv.head(200).to_html(index=False)

    return render_template_string(
        TPL,
        timeframe_options=TIMEFRAME_OPTIONS,
        timeframe=timeframe,
        symbol=symbol,
        months_back=months_back,
        df_head=df_preview,
        total_rows=len(ohlcv),
        now_str=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )

@app.get("/download")
def download():
    symbol = request.args.get("symbol", "").strip().upper()
    timeframe = request.args.get("timeframe", "1h").strip()
    months_back = int(request.args.get("months_back", 6))
    key = (symbol, timeframe, months_back)

    df = CACHE.get(key)
    # Nếu chưa có trong cache (VD: restart), tính lại nhanh
    if df is None:
        api_key = os.getenv('BINANCE_API_KEY', '')
        api_secret = os.getenv('BINANCE_API_SECRET', '')
        collector = BinanceDataCollector(api_key, api_secret, symbol)
        df = collector.fetch_ohlcv(symbol, interval=timeframe, months_back=months_back)
        if df is not None and not df.empty:
            try:
                funding = collector.get_funding_rate(symbol)
                if funding is not None and not funding.empty:
                    df = pd.merge(df, funding, on='timestamp', how='left')
            except Exception:
                pass
            try:
                df = collector.calculate_indicators(df)
            except Exception:
                pass
            try:
                ratio_df = collector.get_long_short_ratio(symbol=symbol, interval=ratio_period(timeframe))
                if ratio_df is not None and not ratio_df.empty:
                    df = pd.merge(df, ratio_df, on='timestamp', how='left')
            except Exception:
                pass
        else:
            flash("Không có dữ liệu để tải.")
            return redirect(url_for("index"))

    # Xuất CSV từ DataFrame
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    mem = io.BytesIO(csv_bytes)
    filename = f"{symbol}_ohlcv_with_indicators_{timeframe}.csv"
    return send_file(mem, mimetype="text/csv", as_attachment=True, download_name=filename)


if __name__ == "__main__":
    # Chạy Flask trực tiếp: python app.py
    port = int(os.getenv("PORT", 5002))
    url = f"http://127.0.0.1:{port}"
    # Mở trình duyệt tự động (tránh mở 2 lần khi debug reloader)
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=True)

