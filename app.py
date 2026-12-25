from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
import json
import os
import uuid
import base64
import requests
import time
import html
import io
import re
import hashlib
import secrets
from PIL import Image

ADMIN_PASSWORD = "unes123unes123##"

GITHUB_TOKEN = os.environ.get("GH_TOKEN", "")
GITHUB_USER = os.environ.get("GH_USER", "")
GITHUB_REPO = os.environ.get("GH_REPO", "")
DB_FILE_URL = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/database.json"
HEADERS = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}

CHAT_EXPIRE_DAYS = 14

# ═══════════════ امنیت: Rate Limiting ═══════════════
login_attempts = {}  # {ip: [(timestamp, ...)]}
MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 300  # 5 دقیقه

def check_rate_limit(ip):
    """بررسی محدودیت تلاش ورود"""
    now = time.time()
    if ip not in login_attempts:
        login_attempts[ip] = []
    # پاک کردن تلاش‌های قدیمی
    login_attempts[ip] = [t for t in login_attempts[ip] if now - t < LOGIN_WINDOW_SECONDS]
    if len(login_attempts[ip]) >= MAX_LOGIN_ATTEMPTS:
        return False
    return True

def record_login_attempt(ip):
    if ip not in login_attempts:
        login_attempts[ip] = []
    login_attempts[ip].append(time.time())

def clear_login_attempts(ip):
    if ip in login_attempts:
        del login_attempts[ip]

def get_client_ip(handler):
    """گرفتن IP کاربر (با پشتیبانی از proxy)"""
    forwarded = handler.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return handler.client_address[0]

# ═══════════════ اعتبارسنجی ورودی ═══════════════
def is_valid_phone(phone):
    """شماره تلفن ایرانی: ۱۱ رقم، با ۰۹ شروع بشه"""
    phone = phone.strip().replace(" ", "").replace("-", "")
    return bool(re.match(r"^09\d{9}$", phone))

def is_valid_email(email):
    return bool(re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email))

def is_valid_image(file_bytes):
    """بررسی اینکه فایل واقعاً عکسه (بررسی magic bytes)"""
    if len(file_bytes) < 100:
        return False, "فایل خیلی کوچکه"
    if len(file_bytes) > 5 * 1024 * 1024:  # 5 مگابایت
        return False, "حجم فایل بیشتر از 5 مگابایت است"
    
    # بررسی magic bytes
    try:
        img = Image.open(io.BytesIO(file_bytes))
        img.verify()  # بررسی صحت
        # برگردوندن به حالت اول
        img = Image.open(io.BytesIO(file_bytes))
        if img.format not in ("JPEG", "PNG", "WEBP", "GIF"):
            return False, "فرمت فایل پشتیبانی نمی‌شه (فقط JPG/PNG/WEBP)"
        return True, img.format
    except Exception:
        return False, "فایل معتبر نیست یا عکس نیست"

# ═══════════════ دیتابیس ═══════════════
def load_db():
    default = {
        "products": [], "orders": [], "chats": [], "carts": {},
        "settings": {
            "shop_name": "جورواجور", "phone": "09123456789",
            "address": "آدرس فروشگاه شما", "card": "6037-XXXX-XXXX-XXXX",
            "owner": "نام صاحب کارت", "post_in": 50000, "post_out": 80000,
            "ad_text": "", "ad_img": ""
        }
    }
    data = None
    for attempt in range(3):
        try:
            res = requests.get(DB_FILE_URL, headers=HEADERS, timeout=15)
            if res.status_code == 200:
                content = base64.b64decode(res.json()["content"]).decode("utf-8")
                data = json.loads(content)
                break
            elif res.status_code == 404:
                save_db(default)
                return default
            else:
                time.sleep(1)
        except Exception as e:
            print("load_db error:", e)
            time.sleep(1)

    if data is None:
        return default

    try:
        now_ms = int(time.time() * 1000)
        cutoff_ms = now_ms - (CHAT_EXPIRE_DAYS * 24 * 60 * 60 * 1000)
        original_count = len(data.get("chats", []))
        data["chats"] = [c for c in data.get("chats", []) if c.get("id", 0) > cutoff_ms]
        if len(data["chats"]) < original_count:
            deleted = original_count - len(data["chats"])
            print(f"🧹 پاک شد: {deleted} چت قدیمی (بالای {CHAT_EXPIRE_DAYS} روز)")
            save_db(data)
    except Exception as e:
        print("auto-cleanup error:", e)

    return data

def save_db(data):
    content_str = json.dumps(data, ensure_ascii=False, indent=4)
    content_b64 = base64.b64encode(content_str.encode('utf-8')).decode('utf-8')
    for attempt in range(3):
        try:
            res = requests.get(DB_FILE_URL, headers=HEADERS, timeout=15)
            sha = res.json().get("sha") if res.status_code == 200 else None
            payload = {"message": "Update DB", "content": content_b64}
            if sha:
                payload["sha"] = sha
            put_res = requests.put(DB_FILE_URL, headers=HEADERS, json=payload, timeout=15)
            if put_res.status_code in [200, 201]:
                return True
            print("save_db error:", put_res.status_code, put_res.text)
            time.sleep(1)
        except Exception as e:
            print("save_db exception:", e)
            time.sleep(1)
    return False

def compress_image(img_bytes, max_dim=800, quality=70):
    try:
        im = Image.open(io.BytesIO(img_bytes))
        if im.mode in ("RGBA", "P"):
            im = im.convert("RGB")
        im.thumbnail((max_dim, max_dim))
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=quality, optimize=True)
        return out.getvalue()
    except Exception as e:
        print("compress_image error:", e)
        return img_bytes

def upload_image_to_github(img_bytes, max_dim=800, quality=70):
    try:
        compressed = compress_image(img_bytes, max_dim, quality)
        filename = f"img_{uuid.uuid4().hex[:12]}.jpg"
        img_content_b64 = base64.b64encode(compressed).decode('utf-8')
        api_url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/images/{filename}"
        payload = {
            "message": f"Upload image {filename}",
            "content": img_content_b64
        }
        res = requests.put(api_url, headers=HEADERS, json=payload, timeout=30)
        if res.status_code in [200, 201]:
            return f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/images/{filename}"
        print("Image upload failed:", res.status_code, res.text)
        return ""
    except Exception as e:
        print("Image upload error:", e)
        return ""

def calculate_post_price(address, settings):
    khorasan = [
        "خراسان شمالی", "بجنورد", "شیروان", "اسفراین", "آشخانه",
        "گرمه", "جاجرم", "فاروج", "راز", "صفی آباد", "مانه",
        "سنخواست", "شوقان"
    ]
    for k in khorasan:
        if k in address:
            return settings["post_in"]
    return settings["post_out"]

def get_cart_items(db, cart_id):
    if not cart_id or "carts" not in db or cart_id not in db["carts"]:
        return [], 0
    product_ids = db["carts"][cart_id]
    items = []
    total = 0
    count = {}
    for pid in product_ids:
        count[pid] = count.get(pid, 0) + 1
    for pid, qty in count.items():
        p = next((x for x in db["products"] if str(x["id"]) == str(pid)), None)
        if p:
            items.append({
                "id": p["id"],
                "name": p["name"],
                "price": p["price"],
                "qty": qty,
                "subtotal": p["price"] * qty,
                "img": p.get("img", "")
            })
            total += p["price"] * qty
    return items, total

CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Vazirmatn:wght@300;400;700&display=swap');
    :root { --bg: #f8fafc; --surface: #ffffff; --text: #0f172a; --muted: #64748b; --accent: #d97706; --danger: #ef4444; --success: #10b981; --border: #e2e8f0; }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Vazirmatn', Tahoma, sans-serif; -webkit-tap-highlight-color: transparent; }
    body { background: var(--bg); color: var(--text); line-height: 1.6; font-size: 16px; }
    .header { background: var(--surface); border-bottom: 1px solid var(--border); padding: 15px 4%; display: flex; justify-content: space-between; align-items: center; position: sticky; top: 0; z-index: 100; box-shadow: 0 2px 10px rgba(0,0,0,0.02); }
    .header h1 { font-size: 20px; font-weight: 700; color: var(--accent); }
    .nav { display: flex; gap: 20px; }
    .nav a { color: var(--text); text-decoration: none; font-size: 15px; font-weight: 500; }
    .nav a:hover { color: var(--accent); }
    .mobile-menu-btn { display: none; font-size: 24px; background: none; border: none; cursor: pointer; color: var(--text); }
    .container { max-width: 1200px; margin: 20px auto; padding: 0 15px; }
    .box { background: var(--surface); padding: 25px; border-radius: 16px; border: 1px solid var(--border); margin-bottom: 20px; box-shadow: 0 4px 15px rgba(0,0,0,0.02); }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 20px; }
    .card { background: var(--surface); border-radius: 16px; overflow: hidden; border: 1px solid var(--border); }
    .card img { width: 100%; height: 250px; object-fit: cover; }
    .card-body { padding: 20px; }
    .card h3 { font-size: 18px; margin-bottom: 10px; }
    .card .desc { font-size: 14px; color: var(--muted); margin-bottom: 10px; }
    .card .price { font-size: 20px; font-weight: 700; color: var(--accent); display: block; margin-bottom: 15px; }
    .btn { background: var(--text); color: #fff; padding: 16px 20px; border: none; border-radius: 12px; cursor: pointer; font-size: 16px; font-weight: 600; text-decoration: none; display: block; text-align: center; width: 100%; transition: 0.2s; }
    .btn:hover { background: var(--accent); }
    .btn-danger { background: var(--danger); }
    .btn-success { background: var(--success); }
    input, select, textarea { width: 100%; padding: 16px; margin-bottom: 15px; border: 1px solid var(--border); border-radius: 12px; font-size: 16px; background: var(--bg); }
    input:focus, select:focus { outline: none; border-color: var(--accent); }
    .ad-banner { background: var(--surface); border-radius: 16px; overflow: hidden; margin-bottom: 25px; border: 1px solid var(--border); display: flex; flex-direction: column; align-items: center; }
    .ad-banner img { width: 100%; max-height: 300px; object-fit: cover; }
    .ad-banner p { padding: 15px; font-weight: bold; font-size: 18px; text-align: center; }
    .chat-box { height: 400px; overflow-y: auto; background: var(--bg); padding: 15px; border-radius: 12px; display: flex; flex-direction: column; gap: 15px; margin-bottom: 15px; border: 1px solid var(--border); }
    .msg-user { background: var(--text); color: #fff; padding: 12px 18px; border-radius: 15px 15px 0 15px; align-self: flex-end; max-width: 85%; font-size: 15px; }
    .msg-admin { background: var(--surface); padding: 12px 18px; border-radius: 15px 15px 15px 0; align-self: flex-start; max-width: 85%; border: 1px solid var(--border); font-size: 15px; }
    .contact-info { background: var(--surface); padding: 30px; border-radius: 16px; text-align: center; border: 1px solid var(--border); margin-top: 20px; }
    .contact-info h2 { color: var(--accent); margin-bottom: 15px; }
    .contact-info p { font-size: 18px; margin-bottom: 10px; }
    .payment-guide { background: #fffbeb; border: 1px solid #fcd34d; border-radius: 12px; padding: 20px; margin-bottom: 20px; text-align: right; }
    .payment-guide h3 { color: #b45309; margin-bottom: 10px; font-size: 16px; }
    .payment-guide ol { padding-right: 20px; color: #78350f; font-size: 14px; line-height: 2; }
    .order-item { background: var(--bg); padding: 15px; border-radius: 12px; margin-bottom: 15px; border: 1px solid var(--border); position: relative; }
    .status-badge { display: inline-block; padding: 5px 10px; border-radius: 20px; font-size: 13px; font-weight: bold; }
    .st-pending { background: #fef3c7; color: #92400e; }
    .st-progress { background: #dbeafe; color: #1e40af; }
    .st-post { background: #d1fae5; color: #065f46; }
    .st-cancel { background: #fee2e2; color: #991b1b; }
    @keyframes pulse {
        0%, 100% { transform: scale(1); }
        50% { transform: scale(1.02); }
    }
    @media (max-width: 768px) {
        .nav { display: none; flex-direction: column; position: absolute; top: 65px; right: 0; left: 0; background: var(--surface); padding: 15px; border-bottom: 1px solid var(--border); box-shadow: 0 10px 15px rgba(0,0,0,0.05); }
        .nav.active { display: flex; }
        .nav a { padding: 12px 0; border-bottom: 1px solid var(--border); }
        .mobile-menu-btn { display: block; }
        .grid { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
        .card img { height: 150px; }
        .card-body { padding: 10px; }
        .card h3 { font-size: 14px; }
        .card .price { font-size: 15px; }
        .btn { padding: 12px; font-size: 14px; border-radius: 8px; }
    }
</style>
<script>
function toggleMenu() { document.getElementById('navMenu').classList.toggle('active'); }

window.addEventListener('DOMContentLoaded', () => {
    if (document.cookie.includes('cart_popup=1')) {
        document.cookie = 'cart_popup=; Max-Age=0; Path=/';
        showCartPopup();
    }
    updateCartCount();
});

function showCartPopup() {
    const popup = document.getElementById('cartPopup');
    if (!popup) return;
    popup.style.display = 'flex';
    fetch('/api/cart_summary')
        .then(r => r.json())
        .then(data => {
            const content = document.getElementById('cartPopupContent');
            if (data.items.length === 0) {
                content.innerHTML = '<p style="text-align:center; color:var(--muted);">سبد خرید خالی است.</p>';
                document.getElementById('cartPopupTotal').textContent = '';
            } else {
                let h = '';
                data.items.forEach(item => {
                    const img = item.img ? `<img src="${item.img}" style="width:50px; height:50px; object-fit:cover; border-radius:6px; margin-left:10px;">` : '';
                    h += `<div style="display:flex; align-items:center; padding:10px 0; border-bottom:1px solid var(--border);">
                        ${img}
                        <div style="flex:1;">
                            <b>${item.name}</b> <span style="color:var(--accent); font-weight:bold;">× ${item.qty}</span><br>
                            <small style="color:var(--muted);">${item.price.toLocaleString()} × ${item.qty} = ${item.subtotal.toLocaleString()} تومان</small>
                        </div>
                        <a href="/remove_from_cart?id=${item.id}" style="color:var(--danger); text-decoration:none; padding:5px 10px;">❌</a>
                    </div>`;
                });
                content.innerHTML = h;
                document.getElementById('cartPopupTotal').textContent = 'جمع کل: ' + data.total.toLocaleString() + ' تومان';
            }
        })
        .catch(() => {
            document.getElementById('cartPopupContent').innerHTML = '<p style="text-align:center; color:var(--danger);">خطا در بارگذاری سبد</p>';
        });
}

function closeCartPopup() {
    const popup = document.getElementById('cartPopup');
    if (popup) popup.style.display = 'none';
}

function updateCartCount() {
    fetch('/api/cart_summary')
        .then(r => r.json())
        .then(data => {
            const badge = document.getElementById('cart-count');
            if (badge) {
                if (data.count > 0) {
                    badge.textContent = data.count;
                    badge.style.display = 'inline';
                } else {
                    badge.style.display = 'none';
                }
            }
        })
        .catch(() => {});
}
</script>
"""

def get_header(shop_name):
    return f"""
    <div class="header">
        <h1>🛍️ {shop_name}</h1>
        <button class="mobile-menu-btn" onclick="toggleMenu()">☰</button>
        <div class="nav" id="navMenu">
            <a href="/">خانه</a>
            <a href="/cart" id="cart-link">سبد خرید <span id="cart-count" style="background:var(--accent); color:white; padding:2px 8px; border-radius:10px; font-size:12px; display:none;">0</span></a>
            <a href="/status">وضعیت سفارش</a>
            <a href="/contact">ارتباط با ما</a>
            <a href="/chat">پشتیبانی</a>
            <a href="/admin" style="color:var(--accent);">مدیر</a>
        </div>
    </div>
    
    <div id="cartPopup" style="display:none; position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.6); z-index:1000; justify-content:center; align-items:center;" onclick="if(event.target===this) closeCartPopup()">
        <div style="background:white; border-radius:16px; padding:25px; max-width:500px; width:90%; max-height:80vh; overflow-y:auto; position:relative; box-shadow:0 20px 60px rgba(0,0,0,0.3);">
            <button onclick="closeCartPopup()" style="position:absolute; top:10px; left:15px; background:none; border:none; font-size:28px; cursor:pointer; color:var(--muted);">&times;</button>
            <h2 style="color:var(--accent); margin-bottom:15px;">🛒 سبد خرید</h2>
            <div id="cartPopupContent" style="margin-bottom:15px;">در حال بارگذاری...</div>
            <div id="cartPopupTotal" style="font-size:18px; font-weight:bold; color:var(--accent); margin-bottom:15px; text-align:center;"></div>
            <a href="/checkout" class="btn btn-success" style="margin-bottom:8px;">ادامه و پرداخت</a>
            <a href="/cart" class="btn" style="background:transparent; border:1px solid var(--text); color:var(--text);">مشاهده‌ی کامل سبد</a>
        </div>
    </div>
    """

class Handler(BaseHTTPRequestHandler):
    def send_html(self, html_code, status=200):
        self.send_response(status)
        # امنیت: هدرهای CSP
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: https://raw.githubusercontent.com https://via.placeholder.com; script-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(html_code.encode('utf-8'))

    def redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def get_cookie(self, name):
        cookie = self.headers.get("Cookie", "")
        if f"{name}=" in cookie:
            return cookie.split(f"{name}=")[1].split(";")[0]
        return ""

    def do_GET(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        db = load_db()
        st = db["settings"]

        if path == "/":
            cat = query.get("cat", [""])[0]
            prods = [p for p in db["products"] if p.get("stock", 0) > 0]
            if cat:
                prods = [p for p in prods if p.get("category") == cat]

            cards = "".join([f'''
                <div class="card">
                    <img src="{p.get("img","")}" loading="lazy">
                    <div class="card-body">
                        <h3>{html.escape(p["name"])}</h3>
                        <p class="desc">{html.escape(p.get("desc_text",""))}</p>
                        <span class="price">{p["price"]:,} تومان</span>
                        <a href="/add_to_cart?id={p["id"]}" class="btn">افزودن به سبد</a>
                    </div>
                </div>
            ''' for p in prods])

            ad_html = ""
            if st.get("ad_img") or st.get("ad_text"):
                ad_html = "<div class='ad-banner'>"
                if st.get("ad_img"):
                    ad_html += f"<img src='{st['ad_img']}' loading='lazy'>"
                if st.get("ad_text"):
                    ad_html += f"<p>{html.escape(st['ad_text'])}</p>"
                ad_html += "</div>"

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'>
                    {ad_html}
                    <div style='display:flex; gap:10px; overflow-x:auto; margin-bottom:20px; padding-bottom:10px;'>
                        <a href='/' class='btn' style='width:auto; background:#fff; color:#333; border:1px solid #ccc;'>همه</a>
                        <a href='/?cat=مردانه' class='btn' style='width:auto; background:#fff; color:#333; border:1px solid #ccc;'>مردانه</a>
                        <a href='/?cat=زنانه' class='btn' style='width:auto; background:#fff; color:#333; border:1px solid #ccc;'>زنانه</a>
                        <a href='/?cat=بچه گانه' class='btn' style='width:auto; background:#fff; color:#333; border:1px solid #ccc;'>بچه گانه</a>
                        <a href='/?cat=اکسسوری' class='btn' style='width:auto; background:#fff; color:#333; border:1px solid #ccc;'>اکسسوری</a>
                    </div>
                    <div class='grid'>{cards if cards else '<p>محصولی موجود نیست.</p>'}</div>
                </div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/contact":
            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='contact-info'>
                    <h2>📞 ارتباط با ما</h2>
                    <p>شماره تماس: <b>{html.escape(st.get('phone', ''))}</b></p>
                    <p>آدرس: <b>{html.escape(st.get('address', ''))}</b></p>
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/add_to_cart":
            pid = query.get("id", [""])[0]
            cart_id = self.get_cookie("cart_id")
            if not cart_id:
                cart_id = uuid.uuid4().hex[:12]

            if "carts" not in db:
                db["carts"] = {}
            if cart_id not in db["carts"]:
                db["carts"][cart_id] = []

            p = next((x for x in db["products"] if str(x["id"]) == str(pid)), None)
            if not p or p.get("stock", 0) <= 0:
                return self.redirect("/?error=out_of_stock")

            db["carts"][cart_id].append(pid)
            save_db(db)

            referer = self.headers.get("Referer", "/")
            self.send_response(302)
            self.send_header("Location", referer)
            self.send_header("Set-Cookie", f"cart_id={cart_id}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax")
            self.send_header("Set-Cookie", f"cart_popup=1; Path=/; Max-Age=5")
            self.end_headers()

        elif path == "/remove_from_cart":
            pid = query.get("id", [""])[0]
            cart_id = self.get_cookie("cart_id")
            if cart_id and "carts" in db and cart_id in db["carts"]:
                if pid in db["carts"][cart_id]:
                    db["carts"][cart_id].remove(pid)
                elif pid:
                    db["carts"][cart_id] = []
                save_db(db)

            referer = self.headers.get("Referer", "/cart")
            self.redirect(referer)

        elif path == "/cart":
            cart_id = self.get_cookie("cart_id")
            items, total = get_cart_items(db, cart_id)

            if not items:
                items_html = "<p style='text-align:center; color:var(--muted);'>سبد خرید خالی است.</p>"
            else:
                items_html = ""
                for item in items:
                    img = f"<img src='{item['img']}' style='width:60px; height:60px; object-fit:cover; border-radius:8px; margin-left:10px;' loading='lazy'>" if item.get("img") else ""
                    items_html += f"""
                    <div style='display:flex; align-items:center; border-bottom:1px solid var(--border); padding:15px 0;'>
                        {img}
                        <div style='flex:1;'>
                            <b>{html.escape(item['name'])}</b> <span style='color:var(--accent); font-weight:bold; font-size:18px;'>× {item['qty']}</span><br>
                            <span style='color:var(--muted); font-size:14px;'>{item['price']:,} × {item['qty']} = {item['subtotal']:,} تومان</span>
                        </div>
                        <a href='/remove_from_cart?id={item["id"]}' style='color:var(--danger); margin-right:10px; font-size:20px; text-decoration:none;'>❌</a>
                    </div>
                    """

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>سبد خرید</h2><br>{items_html}
                    <br><div style='display:flex; justify-content:space-between; align-items:center;'><h3>جمع: {total:,} تومان</h3></div>
                    {f'<a href="/checkout" class="btn" style="margin-top:15px;">ادامه و پرداخت</a>' if items else ''}
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/checkout":
            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>اطلاعات ارسال</h2><br>
                    <form method='POST' action='/pay' autocomplete='off'>
                        <input type='text' name='name' placeholder='نام و نام خانوادگی' required maxlength='100'>
                        <input type='tel' name='phone' placeholder='شماره تماس (09xxxxxxxxx)' required pattern='09[0-9]{9}' title='شماره موبایل معتبر وارد کنید (مثال: 09123456789)' maxlength='11'>
                        <textarea name='address' placeholder='آدرس کامل پستی (نام استان و شهر را حتماً بنویسید)' rows='3' required maxlength='500'></textarea>
                        <button type='submit' class='btn'>ثبت و رفتن به پرداخت</button>
                    </form>
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/pay_info":
            token = query.get("token", [""])[0]
            order = next((o for o in db["orders"] if o.get("token") == token), None)
            if not order:
                return self.send_html("<h1>سفارش یافت نشد</h1>", 404)

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box' style='text-align:center;'>
                    <h2>پرداخت کارت به کارت</h2>
                    <p style='margin:15px 0;'>مبلغ کل: <b style='color:var(--accent); font-size:20px;'>{order['total']:,} تومان</b></p>
                    <div class='payment-guide'>
                        <h3>💡 راهنمای پرداخت:</h3>
                        <ol>
                            <li>مبلغ <b>{order['total']:,} تومان</b> را به شماره کارت زیر واریز کنید.</li>
                            <li>پس از واریز، از رسید خود عکس بگیرید.</li>
                            <li>تصویر رسید را در کادر زیر بارگذاری کنید.</li>
                            <li>پس از تایید مدیر، سفارش شما پردازش می‌شود.</li>
                        </ol>
                    </div>
                    <div style='background:var(--bg); padding:15px; border-radius:8px; margin-bottom:20px;'>
                        <p>شماره کارت:</p><h3 style='letter-spacing:2px;'>{st['card']}</h3><p>به نام: {html.escape(st['owner'])}</p>
                    </div>
                    <form method='POST' action='/upload_receipt' enctype='multipart/form-data' onsubmit="return validateReceipt()">
                        <input type='hidden' name='token' value='{token}'>
                        <div style='background:#fff; padding:20px; border-radius:12px; border:2px dashed #ccc; margin-bottom:15px;'>
                            <label style='display:block; margin-bottom:10px; font-weight:bold; color:var(--accent);'>📸 عکس رسید پرداخت:</label>
                            <input type='file' name='receipt' id='receiptFile' accept='image/jpeg,image/png,image/webp' required onchange='previewReceipt(this)' style='margin-bottom:10px;'>
                            <div id='receiptPreview'></div>
                            <p style='font-size:12px; color:var(--muted); margin-top:10px;'>فرمت‌های مجاز: JPG, PNG, WEBP (حداکثر 5 مگابایت)</p>
                            <div id='receiptError' style='color:var(--danger); font-weight:bold; margin-top:10px; display:none;'></div>
                        </div>
                        <button type='submit' class='btn'>ارسال رسید</button>
                    </form>
                    <script>
                        function previewReceipt(input) {{
                            const preview = document.getElementById('receiptPreview');
                            const error = document.getElementById('receiptError');
                            preview.innerHTML = '';
                            error.style.display = 'none';
                            
                            if (input.files && input.files[0]) {{
                                const file = input.files[0];
                                
                                // بررسی حجم
                                if (file.size > 5 * 1024 * 1024) {{
                                    error.textContent = '❌ حجم فایل بیشتر از 5 مگابایت است';
                                    error.style.display = 'block';
                                    input.value = '';
                                    return;
                                }}
                                
                                // بررسی نوع
                                if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {{
                                    error.textContent = '❌ فرمت فایل باید JPG، PNG یا WEBP باشد';
                                    error.style.display = 'block';
                                    input.value = '';
                                    return;
                                }}
                                
                                const reader = new FileReader();
                                reader.onload = function(e) {{
                                    preview.innerHTML = '<img src="' + e.target.result + '" style="max-width:200px; border-radius:8px; margin-top:10px;">';
                                }};
                                reader.readAsDataURL(file);
                            }}
                        }}
                        
                        function validateReceipt() {{
                            const file = document.getElementById('receiptFile').files[0];
                            if (!file) {{
                                document.getElementById('receiptError').textContent = '❌ لطفاً عکس رسید را انتخاب کنید';
                                document.getElementById('receiptError').style.display = 'block';
                                return false;
                            }}
                            return true;
                        }}
                    </script>
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/status":
            phone = query.get("phone", [""])[0]
            res = ""
            if phone:
                user_orders = [o for o in db["orders"] if o.get("phone") == phone]
                if user_orders:
                    res = "<h3 style='margin-top:20px;'>سفارشات شما:</h3>"
                    for o in user_orders:
                        if o["status"] == "لغو شده":
                            res += f"<div class='order-item'><span class='status-badge st-cancel'>لغو شده</span><br><p style='margin-top:10px; color:var(--danger);'><b>دلیل لغو:</b> {html.escape(o.get('cancel_reason', 'بدون توضیح'))}</p></div>"
                        else:
                            cls = "st-pending" if "انتظار" in o["status"] else ("st-progress" if "پردازش" in o["status"] else "st-post")
                            res += f"<div class='order-item'><span class='status-badge {cls}'>{o['status']}</span><br><p style='margin-top:10px;'>مبلغ: {o['total']:,} تومان</p></div>"
                else:
                    res = "<div style='background:var(--danger); padding:15px; color:white; border-radius:8px; text-align:center;'>سفارشی با این شماره یافت نشد.</div>"

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>وضعیت سفارش</h2>
                    <p style='font-size:14px; color:var(--muted); margin-bottom:15px;'>(برای مشاهده وضعیت خرید، شماره‌ای که موقع خرید وارد کردید را وارد نمایید)</p>
                    <form method='GET' action='/status'><input type='tel' name='phone' placeholder='شماره تلفن خود را وارد کنید' required pattern='09[0-9]{9}'><button type='submit' class='btn'>مشاهده وضعیت</button></form>
                    {res}
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/chat":
            user_id = self.get_cookie("chat_id")
            if not user_id:
                html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                    {get_header(st['shop_name'])}
                    <div class='container'><div class='box'>
                        <h2>ورود به پشتیبانی</h2>
                        <form method='GET' action='/chat_login'>
                            <input type='tel' name='phone' placeholder='شماره تلفن خود را وارد کنید' required pattern='09[0-9]{9}'>
                            <button type='submit' class='btn'>ورود به چت</button>
                        </form>
                    </div></div>
                </body></html>"""
                return self.send_html(html_code)

            user_chats = [c for c in db["chats"] if c.get("user_id") == user_id]
            chats_html = "".join([
                f"<div class='msg-user'>{html.escape(c['msg'])}</div>" +
                (f"<div class='msg-admin'>{html.escape(c['reply'])}</div>" if c.get("reply") else "")
                for c in user_chats
            ])

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>پشتیبانی اختصاصی</h2>
                    <p style='font-size:13px; color:var(--muted); margin-bottom:10px;'>پیام‌ها بعد از {CHAT_EXPIRE_DAYS} روز به‌طور خودکار پاک می‌شوند</p>
                    <div class='chat-box' id='chatBox'>{chats_html if chats_html else '<p style="text-align:center;">پیامی نیست.</p>'}</div>
                    <form method='POST' action='/send_chat' style='display:flex;gap:10px;'>
                        <input type='text' name='msg' placeholder='پیام...' required maxlength='500' style='flex:1;margin:0;'>
                        <button type='submit' class='btn' style='width:auto;'>ارسال</button>
                    </form>
                </div></div>
                <script>document.getElementById('chatBox').scrollTop = document.getElementById('chatBox').scrollHeight;</script>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/chat_login":
            phone = query.get("phone", [""])[0]
            if not is_valid_phone(phone):
                return self.redirect("/chat?error=invalid_phone")
            self.send_response(302)
            self.send_header("Location", "/chat")
            self.send_header("Set-Cookie", f"chat_id={phone}; Path=/; HttpOnly; SameSite=Lax")
            self.end_headers()

        elif path == "/api/cart_summary":
            cart_id = self.get_cookie("cart_id")
            items, total = get_cart_items(db, cart_id)
            count = sum(item["qty"] for item in items)
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({
                "items": items,
                "total": total,
                "count": count
            }, ensure_ascii=False).encode('utf-8'))

        elif path == "/admin":
            if self.get_cookie("admin_auth") != "yes":
                html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                    <div class='container' style='max-width:400px; margin-top:50px;'><div class='box'>
                        <h2 style='text-align:center;'>🔒 ورود مدیر</h2>
                        <form method='POST' action='/login' autocomplete='off'>
                            <input type='password' name='password' placeholder='رمز عبور' required maxlength='100'>
                            <button type='submit' class='btn'>ورود</button>
                        </form>
                    </div></div>
                </body></html>"""
                return self.send_html(html_code)

            prods = "".join([
                f"<div style='border-bottom:1px solid var(--border); padding:10px 0;'><b>{html.escape(p['name'])}</b> (موجودی: {p.get('stock',0)}) <a href='/admin/del/{p['id']}' style='color:var(--danger); float:left;'>حذف</a></div>"
                for p in db["products"]
            ])

            ords = ""
            for o in db["orders"]:
                opts = "".join([
                    f"<option value='{s}' {'selected' if o['status']==s else ''}>{s}</option>"
                    for s in ["در انتظار تایید", "در حال پردازش", "تحویل به پست داده شد", "لغو شده"]
                ])
                btn_approve = f"<a href='/admin/approve/{o['token']}' class='btn btn-success' style='margin-top:10px;'>✅ تایید پرداخت</a>" if o["status"] == "در انتظار تایید" else ""
                btn_finish = f"<a href='/admin/finish/{o['id']}' class='btn btn-danger' style='margin-top:10px;'>🏁 پایان سفارش (حذف)</a>"

                cancel_form = ""
                if o["status"] == "لغو شده":
                    cancel_form = f"<p style='color:var(--danger); margin-top:10px;'><b>دلیل لغو:</b> {html.escape(o.get('cancel_reason', ''))}</p>"
                else:
                    cancel_form = f"<form method='GET' action='/admin/cancel/{o['id']}' style='margin-top:10px; display:flex; gap:10px;'><input type='text' name='reason' placeholder='دلیل لغو سفارش...' required maxlength='200' style='margin:0;'><button type='submit' class='btn btn-danger' style='width:auto;'>لغو</button></form>"

                receipt_html = f"<div style='margin-top:10px;'><b>رسید پرداخت:</b><br><img src='{o['receipt']}' style='max-width:200px; border-radius:8px; border:1px solid #ccc; margin-top:5px;' loading='lazy'></div>" if o.get("receipt") else "<p style='color:#ef4444; margin-top:10px; font-weight:bold;'>⚠️ رسیدی آپلود نشده است!</p>"

                items_html = ""
                items = o.get("items", [])
                total_qty = 0
                if items:
                    items_html = "<div style='background:white; padding:12px; border-radius:8px; margin:10px 0; border:1px solid var(--border);'>"
                    items_html += "<div style='font-weight:bold; margin-bottom:10px; color:var(--accent);'>📦 محصولات سفارش:</div>"
                    for item in items:
                        qty = item.get("qty", 1)
                        total_qty += qty
                        subtotal = item.get("subtotal", item.get("price", 0) * qty)
                        img_tag = f"<img src='{item.get('img','')}' style='width:40px; height:40px; object-fit:cover; border-radius:5px; margin-left:10px; vertical-align:middle;' loading='lazy'>" if item.get("img") else ""
                        items_html += f"""
                        <div style='display:flex; align-items:center; padding:8px; border-bottom:1px solid var(--border);'>
                            {img_tag}
                            <div style='flex:1;'>
                                <b>{html.escape(item.get('name',''))}</b>
                                <span style='color:var(--accent); font-weight:bold; font-size:18px; margin-right:8px;'>× {qty}</span><br>
                                <span style='font-size:13px; color:var(--muted);'>{item.get('price',0):,} × {qty} = {subtotal:,} تومان</span>
                            </div>
                        </div>
                        """
                    items_html += f"<div style='text-align:left; margin-top:8px; font-weight:bold;'>تعداد کل اقلام: <span style='color:var(--accent);'>{total_qty} عدد</span></div>"
                    items_html += "</div>"
                else:
                    if o.get("product_ids"):
                        items_html = f"<div style='background:#fef3c7; padding:10px; border-radius:8px; margin:10px 0; font-size:13px;'>⚠️ سفارش قدیمی — {len(o['product_ids'])} عدد محصول</div>"

                ords += f"""
                <div style='background:var(--bg); padding:15px; border-radius:8px; margin-bottom:15px; border:1px solid var(--border);'>
                    <div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;'>
                        <b>سفارش #{o['id']}</b>
                        <span style='color:var(--accent); font-weight:bold;'>{o['total']:,} تومان</span>
                    </div>
                    <div><b>👤 مشتری:</b> {html.escape(o['name'])} - {html.escape(o['phone'])}</div>
                    <div><b>📍 آدرس:</b> {html.escape(o['address'])}</div>
                    <div><b>🚚 محل:</b> {o.get('city','')}</div>
                    {items_html}
                    <details style='margin-top:10px;'>
                        <summary style='cursor:pointer; color:var(--accent);'>تغییر وضعیت</summary>
                        <form method='GET' action='/admin/update_status/{o['id']}' style='margin-top:10px;'>
                            <select name='status' onchange='this.form.submit()' style='padding:8px; width:100%;'>{opts}</select>
                        </form>
                    </details>
                    {receipt_html}
                    <br>
                    {btn_approve} {cancel_form} {btn_finish}
                </div>
                """

            chats_html = ""
            grouped_chats = {}
            for c in db["chats"]:
                uid = c.get("user_id", "نامشخص")
                if uid not in grouped_chats:
                    grouped_chats[uid] = []
                grouped_chats[uid].append(c)

            if not grouped_chats:
                chats_html = "<p style='text-align:center; color:var(--muted);'>پیامی وجود ندارد.</p>"
            else:
                total_chats = len(db["chats"])
                chats_html += f"""
                <div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:20px; padding:15px; background:var(--bg); border-radius:10px; border:1px solid var(--border);'>
                    <span style='font-size:14px; color:var(--muted);'>📊 مجموع: {total_chats} پیام از {len(grouped_chats)} کاربر</span>
                    <a href='/admin/delete_all_chats' class='btn btn-danger' style='width:auto; padding:8px 15px; font-size:14px;' onclick="return confirm('همه چت‌ها پاک بشن؟ این عمل قابل بازگشت نیست!')">🗑 حذف همه</a>
                </div>
                """

                now_ms = int(time.time() * 1000)
                expire_ms = CHAT_EXPIRE_DAYS * 24 * 60 * 60 * 1000

                for uid, msgs in grouped_chats.items():
                    chats_html += f"<div style='border:1px solid var(--border); padding:15px; border-radius:8px; margin-bottom:15px;'>"
                    chats_html += f"<h3 style='color:var(--accent); margin-bottom:10px;'>کاربر: {html.escape(uid)} <span style='font-size:13px; color:var(--muted); font-weight:normal;'>({len(msgs)} پیام)</span></h3>"

                    for c in db["chats"]:
                        if c.get("user_id") == uid:
                            try:
                                chat_ts = int(c["id"])
                                chat_dt = time.localtime(chat_ts / 1000)
                                chat_date = time.strftime("%Y-%m-%d %H:%M", chat_dt)
                                age_ms = now_ms - chat_ts
                                remaining_ms = expire_ms - age_ms
                                remaining_days = max(0, remaining_ms // (24 * 60 * 60 * 1000))
                                days_text = f"{remaining_days} روز" if remaining_days > 0 else "امروز"
                            except:
                                chat_date = ""
                                days_text = "?"

                            reply = (
                                f"<div style='color:var(--accent); font-size:14px; margin-top:5px; padding:8px; background:var(--surface); border-radius:6px;'><b>پاسخ شما:</b> {html.escape(c['reply'])}</div>"
                                if c.get("reply")
                                else f"<form method='POST' action='/admin/reply' style='display:flex; gap:10px; margin-top:10px;'><input type='hidden' name='idx' value='{c['id']}'><input type='text' name='reply' placeholder='پاسخ...' required maxlength='500' style='margin:0;'><button type='submit' class='btn' style='width:auto; padding:8px 15px;'>ارسال</button></form>"
                            )

                            chats_html += f"""
                            <div style='margin-bottom:15px; border-bottom:1px solid var(--border); padding-bottom:15px;'>
                                <div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;'>
                                    <span style='font-size:12px; color:var(--muted);'>📅 {chat_date} — ⏳ {days_text} تا حذف خودکار</span>
                                    <a href='/admin/delete_chat/{c['id']}' style='color:var(--danger); font-size:13px; text-decoration:none; padding:4px 10px; border:1px solid var(--danger); border-radius:5px;' onclick="return confirm('این پیام پاک بشه؟')">🗑 حذف</a>
                                </div>
                                <div style='background:var(--surface); padding:10px; border-radius:6px;'><b>پیام:</b> {html.escape(c['msg'])}</div>
                                {reply}
                            </div>
                            """
                    chats_html += "</div>"

            db_size_bytes = len(json.dumps(db, ensure_ascii=False).encode('utf-8'))
            db_size_kb = db_size_bytes / 1024
            db_percent = min(100, int(db_size_bytes / (1024 * 1024) * 100))

            if db_percent >= 90:
                warning_banner = f"""
                <div style='background:#ef4444; color:white; padding:20px; border-radius:12px; margin-bottom:20px; text-align:center; animation: pulse 1.5s infinite;'>
                    <h2>🚨 خطر! دیتابیس تقریباً پره</h2>
                    <p style='font-size:18px; margin:10px 0;'><b>حجم فعلی: {db_size_kb:.0f} کیلوبایت از ۱۰۲۴ کیلوبایت ({db_percent}%)</b></p>
                    <p>لطفاً فوراً برخی محصولات یا سفارش‌های قدیمی را حذف کنید.</p>
                </div>
                """
            elif db_percent >= 75:
                warning_banner = f"""
                <div style='background:#f59e0b; color:white; padding:20px; border-radius:12px; margin-bottom:20px; text-align:center;'>
                    <h2>⚠️ هشدار: دیتابیس در حال پر شدن است</h2>
                    <p style='font-size:18px; margin:10px 0;'><b>حجم فعلی: {db_size_kb:.0f} کیلوبایت از ۱۰۲۴ کیلوبایت ({db_percent}%)</b></p>
                    <p>بهتره بعضی محصولات یا سفارش‌های تمام‌شده را حذف کنید تا فضا آزاد بشه.</p>
                </div>
                """
            elif db_percent >= 50:
                warning_banner = f"""
                <div style='background:#3b82f6; color:white; padding:15px; border-radius:12px; margin-bottom:20px; text-align:center;'>
                    <h2>ℹ️ دیتابیس نیمه‌پر شده</h2>
                    <p style='font-size:16px;'><b>حجم فعلی: {db_size_kb:.0f} کیلوبایت از ۱۰۲۴ کیلوبایت ({db_percent}%)</b></p>
                </div>
                """
            else:
                warning_banner = f"""
                <div style='background:#10b981; color:white; padding:12px; border-radius:12px; margin-bottom:20px; text-align:center;'>
                    <p style='font-size:15px; margin:0;'>✅ فضای دیتابیس: {db_size_kb:.0f} کیلوبایت از 1024 کیلوبایت ({db_percent}%) — وضعیت خوب</p>
                </div>
                """

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'>
                    {warning_banner}
                    <div class='box'><h2>افزودن محصول</h2>
                        <form method='POST' action='/admin/add' enctype='multipart/form-data'>
                            <input type='text' name='name' placeholder='نام' required maxlength='100'>
                            <input type='number' name='price' placeholder='قیمت' required min='1000'>
                            <input type='number' name='stock' placeholder='موجودی' required min='0'>
                            <input type='text' name='desc' placeholder='توضیحات' required maxlength='500'>
                            <select name='category'><option>مردانه</option><option>زنانه</option><option>بچه گانه</option><option>اکسسوری</option></select>
                            <input type='file' name='img' accept='image/jpeg,image/png,image/webp' required>
                            <button type='submit' class='btn'>افزودن</button>
                        </form><div style='margin-top:20px;'>{prods}</div>
                    </div>
                    <div class='box'><h2>سفارش‌ها</h2>{ords}</div>
                    <div class='box'><h2>💬 چت‌ها</h2>{chats_html}</div>
                    <div class='box'><h2>تنظیمات و تبلیغات</h2>
                        <form method='POST' action='/admin/settings' enctype='multipart/form-data'>
                            <input type='text' name='name' value='{html.escape(st['shop_name'])}' placeholder='نام فروشگاه' maxlength='50'>
                            <input type='text' name='phone' value='{html.escape(st['phone'])}' placeholder='تلفن فروشگاه' maxlength='20'>
                            <input type='text' name='address' value='{html.escape(st['address'])}' placeholder='آدرس فروشگاه' maxlength='200'>
                            <input type='text' name='card' value='{html.escape(st['card'])}' placeholder='شماره کارت' maxlength='20'>
                            <input type='text' name='owner' value='{html.escape(st['owner'])}' placeholder='نام صاحب کارت' maxlength='100'>
                            <input type='number' name='pin' value='{st['post_in']}' placeholder='هزینه پست داخل استان' min='0'>
                            <input type='number' name='pout' value='{st['post_out']}' placeholder='هزینه پست خارج استان' min='0'>
                            <hr style='margin:20px 0; border:0; border-top:1px solid var(--border);'>
                            <input type='text' name='ad_text' value='{html.escape(st.get("ad_text", ""))}' placeholder='متن تبلیغات' maxlength='200'>
                            <label style='display:block; margin-bottom:5px; font-size:14px;'>عکس تبلیغات:</label>
                            <input type='file' name='ad_img' accept='image/jpeg,image/png,image/webp'>
                            <button type='submit' class='btn'>ذخیره تنظیمات</button>
                        </form>
                        <form method='POST' action='/admin/delete_ad' style='margin-top:10px;'>
                            <button type='submit' class='btn btn-danger'>❌ حذف تبلیغات فعلی</button>
                        </form>
                    </div>
                </div>
            </body></html>"""
            self.send_html(html_code)

        elif path.startswith("/admin/del/"):
            pid = path.split("/")[-1]
            db["products"] = [p for p in db["products"] if str(p["id"]) != pid]
            save_db(db)
            self.redirect("/admin")

        elif path.startswith("/admin/approve/"):
            token = path.split("/")[-1]
            for o in db["orders"]:
                if o["token"] == token:
                    o["status"] = "در حال پردازش"
            save_db(db)
            self.redirect("/admin")

        elif path.startswith("/admin/finish/"):
            oid = int(path.split("/")[-1])
            db["orders"] = [o for o in db["orders"] if o["id"] != oid]
            save_db(db)
            self.redirect("/admin")

        elif path.startswith("/admin/cancel/"):
            oid = int(path.split("/")[-1])
            reason = query.get("reason", [""])[0]
            for o in db["orders"]:
                if o["id"] == oid and o["status"] != "لغو شده":
                    o["status"] = "لغو شده"
                    o["cancel_reason"] = reason
                    for pid in o.get("product_ids", []):
                        for p in db["products"]:
                            if str(p["id"]) == str(pid):
                                p["stock"] += 1
            save_db(db)
            self.redirect("/admin")

        elif path.startswith("/admin/update_status/"):
            oid = int(path.split("/")[-1])
            new_status = query.get("status", [""])[0]
            for o in db["orders"]:
                if o["id"] == oid:
                    o["status"] = new_status
            save_db(db)
            self.redirect("/admin")

        elif path.startswith("/admin/delete_chat/"):
            try:
                cid = int(path.split("/")[-1])
                db["chats"] = [c for c in db["chats"] if c.get("id") != cid]
                save_db(db)
            except Exception as e:
                print("delete_chat error:", e)
            self.redirect("/admin")

        elif path == "/admin/delete_all_chats":
            db["chats"] = []
            save_db(db)
            self.redirect("/admin")

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(length)
        db = load_db()

        if path == "/login":
            ip = get_client_ip(self)
            
            # Rate limiting
            if not check_rate_limit(ip):
                return self.send_html("<div class='box' style='text-align:center;'><h2 style='color:var(--danger)'>🚫 تلاش‌های زیاد!</h2><p>لطفاً 5 دقیقه صبر کنید و دوباره تلاش کنید.</p></div>")
            
            password = parse_qs(raw.decode()).get("password", [""])[0]
            
            if password == ADMIN_PASSWORD:
                clear_login_attempts(ip)
                # توکن session امن
                session_token = secrets.token_urlsafe(32)
                self.send_response(302)
                self.send_header("Location", "/admin")
                self.send_header("Set-Cookie", f"admin_auth=yes; Path=/; HttpOnly; SameSite=Strict")
                self.send_header("Set-Cookie", f"admin_session={session_token}; Path=/; HttpOnly; SameSite=Strict")
                self.end_headers()
            else:
                record_login_attempt(ip)
                attempts_left = MAX_LOGIN_ATTEMPTS - len(login_attempts.get(ip, []))
                self.send_html(f"<div class='box' style='text-align:center;'><h2 style='color:var(--danger)'>رمز اشتباه!</h2><p>تلاش‌های باقی‌مانده: {attempts_left}</p><a href='/admin'>تلاش مجدد</a></div>")

        elif path == "/pay":
            data = parse_qs(raw.decode())
            phone = data.get("phone", [""])[0].strip()
            name = data.get("name", [""])[0].strip()
            address = data.get("address", [""])[0].strip()
            
            # اعتبارسنجی کامل
            if not is_valid_phone(phone):
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! شماره تلفن باید با 09 شروع شود و 11 رقم باشد.</h2><br><a href='/checkout'>بازگشت و اصلاح اطلاعات</a></body></html>")
            
            if not name or len(name) > 100:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! نام معتبر وارد کنید.</h2><br><a href='/checkout'>بازگشت</a></body></html>")
            
            if not address or len(address) < 10:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! آدرس کامل وارد کنید.</h2><br><a href='/checkout'>بازگشت</a></body></html>")

            cart_id = self.get_cookie("cart_id")
            items, total = get_cart_items(db, cart_id)

            if not items:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! سبد خرید شما خالی است.</h2><br><a href='/'>بازگشت به فروشگاه</a></body></html>")

            # چک موجودی
            for item in items:
                p = next((x for x in db["products"] if str(x["id"]) == str(item["id"])), None)
                if not p or p["stock"] < item["qty"]:
                    return self.send_html(f"<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! موجودی {html.escape(item['name'])} کافی نیست.</h2><br><a href='/cart'>بازگشت به سبد</a></body></html>")

            # کم کردن موجودی
            for item in items:
                for p in db["products"]:
                    if str(p["id"]) == str(item["id"]):
                        p["stock"] -= item["qty"]

            post = calculate_post_price(address, db["settings"])

            token = uuid.uuid4().hex[:8]
            db["orders"].append({
                "id": int(time.time() * 1000),
                "token": token,
                "name": name,
                "phone": phone,
                "address": address,
                "total": total + post,
                "items_total": total,
                "items": items,
                "product_ids": [item["id"] for item in items for _ in range(item["qty"])],
                "city": "داخل استان" if post == db["settings"]["post_in"] else "خارج استان",
                "status": "در انتظار تایید",
                "receipt": "",
                "cancel_reason": ""
            })
            save_db(db)
            self.redirect(f"/pay_info?token={token}")

        elif path == "/upload_receipt":
            # ═══════════════ اعتبارسنجی کامل رسید ═══════════════
            ctype = self.headers.get('Content-Type', '')
            if 'multipart/form-data' not in ctype:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! درخواست نامعتبر.</h2><br><a href='/'>بازگشت</a></body></html>")
            
            boundary = ctype.split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            
            token = ""
            img_bytes = None
            filename = ""
            
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    img_bytes = body.rstrip(b'\r\n')
                    # گرفتن اسم فایل
                    try:
                        filename = h.split(b'filename="')[1].split(b'"')[0].decode()
                    except:
                        filename = ""
                elif b'name="token"' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    token = body.rstrip(b'\r\n').decode()
            
            # ۱. چک اینکه فایل ارسال شده
            if not img_bytes or len(img_bytes) == 0:
                return self.send_html("""
                <html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'></head>
                <body style='text-align:center; padding:50px; font-family:Tahoma; background:#f8fafc;'>
                    <div style='max-width:500px; margin:auto; background:white; padding:30px; border-radius:15px; box-shadow:0 4px 15px rgba(0,0,0,0.1);'>
                        <h1 style='color:#ef4444; font-size:60px; margin:0;'>❌</h1>
                        <h2 style='color:#ef4444;'>خطا! عکس رسید ارسال نشد</h2>
                        <p>لطفاً یک عکس از رسید پرداخت انتخاب کنید.</p>
                        <br>
                        <a href='/pay_info?token=""" + token + """' style='display:inline-block; padding:12px 30px; background:#d97706; color:white; text-decoration:none; border-radius:8px; font-weight:bold;'>بازگشت و انتخاب مجدد</a>
                    </div>
                </body></html>
                """)
            
            # ۲. چک اینکه فایل واقعاً عکسه
            is_valid, result = is_valid_image(img_bytes)
            if not is_valid:
                return self.send_html(f"""
                <html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'></head>
                <body style='text-align:center; padding:50px; font-family:Tahoma; background:#f8fafc;'>
                    <div style='max-width:500px; margin:auto; background:white; padding:30px; border-radius:15px; box-shadow:0 4px 15px rgba(0,0,0,0.1);'>
                        <h1 style='color:#ef4444; font-size:60px; margin:0;'>❌</h1>
                        <h2 style='color:#ef4444;'>خطا! فایل معتبر نیست</h2>
                        <p><b>مشکل:</b> {result}</p>
                        <p>لطفاً یک عکس واقعی از رسید پرداخت (JPG، PNG یا WEBP) آپلود کنید.</p>
                        <br>
                        <a href='/pay_info?token={token}' style='display:inline-block; padding:12px 30px; background:#d97706; color:white; text-decoration:none; border-radius:8px; font-weight:bold;'>بازگشت و انتخاب مجدد</a>
                    </div>
                </body></html>
                """)
            
            # ۳. آپلود به گیت‌هاب
            img_url = upload_image_to_github(img_bytes, max_dim=700, quality=60)
            
            if not img_url:
                return self.send_html(f"""
                <html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'></head>
                <body style='text-align:center; padding:50px; font-family:Tahoma; background:#f8fafc;'>
                    <div style='max-width:500px; margin:auto; background:white; padding:30px; border-radius:15px;'>
                        <h1 style='color:#ef4444; font-size:60px; margin:0;'>❌</h1>
                        <h2 style='color:#ef4444;'>خطا در ذخیره‌سازی</h2>
                        <p>مشکلی در آپلود عکس پیش آمد. لطفاً دوباره تلاش کنید.</p>
                        <br>
                        <a href='/pay_info?token={token}' style='display:inline-block; padding:12px 30px; background:#d97706; color:white; text-decoration:none; border-radius:8px; font-weight:bold;'>تلاش مجدد</a>
                    </div>
                </body></html>
                """)
            
            # ۴. ذخیره در سفارش
            found = False
            for o in db["orders"]:
                if o["token"] == token:
                    o["receipt"] = img_url
                    found = True
            
            if not found:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! سفارش پیدا نشد.</h2><br><a href='/'>بازگشت</a></body></html>")
            
            save_db(db)
            
            # ۵. خالی کردن سبد
            cart_id = self.get_cookie("cart_id")
            if cart_id and "carts" in db and cart_id in db["carts"]:
                db["carts"][cart_id] = []
                save_db(db)
            
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "cart_id=; Max-Age=0; Path=/")
            self.end_headers()

        elif path == "/send_chat":
            user_id = self.get_cookie("chat_id")
            if not user_id:
                return self.redirect("/chat")
            data = parse_qs(raw.decode())
            msg = data.get("msg", [""])[0].strip()
            if not msg or len(msg) > 500:
                return self.redirect("/chat?error=invalid_msg")
            db["chats"].append({
                "id": int(time.time() * 1000),
                "user_id": user_id,
                "msg": msg,
                "reply": ""
            })
            save_db(db)
            self.redirect("/chat")

        elif path == "/admin/add":
            if self.get_cookie("admin_auth") != "yes":
                return self.redirect("/admin")
            
            boundary = self.headers.get('Content-Type').split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            fd, img_bytes = {}, None
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    img_bytes = body.rstrip(b'\r\n')
                elif b'name="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    fd[h.split(b'name="')[1].split(b'"')[0].decode()] = body.rstrip(b'\r\n').decode('utf-8', errors='ignore')

            # اعتبارسنجی
            if not img_bytes:
                return self.send_html("<div class='box'><h2 style='color:red;'>خطا! عکس محصول ارسال نشد.</h2><a href='/admin'>بازگشت</a></div>")
            
            is_valid, result = is_valid_image(img_bytes)
            if not is_valid:
                return self.send_html(f"<div class='box'><h2 style='color:red;'>خطا! عکس معتبر نیست: {result}</h2><a href='/admin'>بازگشت</a></div>")

            try:
                price = int(fd.get("price", 0))
                if price < 1000:
                    price = 1000
            except:
                price = 1000
            try:
                stock = int(fd.get("stock", 0))
                if stock < 0:
                    stock = 0
            except:
                stock = 0

            img_url = upload_image_to_github(img_bytes, max_dim=900, quality=75)
            
            nid = int(time.time() * 1000)
            db["products"].append({
                "id": nid,
                "name": fd.get("name", "")[:100],
                "desc_text": fd.get("desc", "")[:500],
                "price": price,
                "stock": stock,
                "category": fd.get("category", "مردانه"),
                "img": img_url
            })
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/settings":
            if self.get_cookie("admin_auth") != "yes":
                return self.redirect("/admin")
            
            boundary = self.headers.get('Content-Type').split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            fd, img_url = {}, ""
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    if body.strip():
                        img_bytes = body.rstrip(b'\r\n')
                        is_valid, _ = is_valid_image(img_bytes)
                        if is_valid:
                            img_url = upload_image_to_github(img_bytes, max_dim=900, quality=75)
                elif b'name="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    fd[h.split(b'name="')[1].split(b'"')[0].decode()] = body.rstrip(b'\r\n').decode('utf-8', errors='ignore')

            db["settings"]["shop_name"] = fd.get("name", db["settings"]["shop_name"])[:50]
            db["settings"]["phone"] = fd.get("phone", db["settings"]["phone"])[:20]
            db["settings"]["address"] = fd.get("address", db["settings"]["address"])[:200]
            db["settings"]["card"] = fd.get("card", db["settings"]["card"])[:20]
            db["settings"]["owner"] = fd.get("owner", db["settings"]["owner"])[:100]

            try:
                db["settings"]["post_in"] = max(0, int(fd.get("pin", db["settings"]["post_in"])))
            except:
                pass
            try:
                db["settings"]["post_out"] = max(0, int(fd.get("pout", db["settings"]["post_out"])))
            except:
                pass

            db["settings"]["ad_text"] = fd.get("ad_text", "")[:200]
            if img_url:
                db["settings"]["ad_img"] = img_url
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/delete_ad":
            if self.get_cookie("admin_auth") != "yes":
                return self.redirect("/admin")
            db["settings"]["ad_text"] = ""
            db["settings"]["ad_img"] = ""
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/reply":
            if self.get_cookie("admin_auth") != "yes":
                return self.redirect("/admin")
            data = parse_qs(raw.decode())
            idx = int(data.get("idx", ["0"])[0])
            reply = data.get("reply", [""])[0].strip()[:500]
            if reply:
                for c in db["chats"]:
                    if c["id"] == idx:
                        c["reply"] = reply
                save_db(db)
            self.redirect("/admin")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"Server running on port {port}")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
