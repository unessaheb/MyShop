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
from PIL import Image

ADMIN_PASSWORD = "unes123unes123##"

GITHUB_TOKEN = os.environ.get("GH_TOKEN", "")
GITHUB_USER = os.environ.get("GH_USER", "")
GITHUB_REPO = os.environ.get("GH_REPO", "")
DB_FILE_URL = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/database.json"
HEADERS = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}

CHAT_EXPIRE_DAYS = 14

def load_db():
    default = {
        "products": [], "orders": [], "chats": [],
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
<script>function toggleMenu() { document.getElementById('navMenu').classList.toggle('active'); }</script>
"""

def get_header(shop_name):
    return f"""
    <div class="header">
        <h1>🛍️ {shop_name}</h1>
        <button class="mobile-menu-btn" onclick="toggleMenu()">☰</button>
        <div class="nav" id="navMenu">
            <a href="/">خانه</a>
            <a href="/cart">سبد خرید</a>
            <a href="/status">وضعیت سفارش</a>
            <a href="/contact">ارتباط با ما</a>
            <a href="/chat">پشتیبانی</a>
            <a href="/admin" style="color:var(--accent);">مدیر</a>
        </div>
    </div>
    """

class Handler(BaseHTTPRequestHandler):
    def send_html(self, html_code, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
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
                    <img src="{p.get("img","")}">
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
                    ad_html += f"<img src='{st['ad_img']}'>"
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
            cart = json.loads(self.get_cookie("cart") or "[]")
            cart.append(query.get("id", [""])[0])
            self.send_response(302)
            self.send_header("Location", "/cart")
            self.send_header("Set-Cookie", f"cart={json.dumps(cart)}; Path=/")
            self.end_headers()

        elif path == "/remove_from_cart":
            cart = json.loads(self.get_cookie("cart") or "[]")
            pid = query.get("id", [""])[0]
            if pid in cart:
                cart.remove(pid)
            self.send_response(302)
            self.send_header("Location", "/cart")
            self.send_header("Set-Cookie", f"cart={json.dumps(cart)}; Path=/")
            self.end_headers()

        elif path == "/cart":
            cart = json.loads(self.get_cookie("cart") or "[]")
            items_html, total = "", 0
            for pid in cart:
                p = next((x for x in db["products"] if str(x["id"]) == pid), None)
                if p:
                    items_html += f"<div style='display:flex; justify-content:space-between; border-bottom:1px solid var(--border); padding:15px 0;'><span>{html.escape(p['name'])}</span><span>{p['price']:,} <a href='/remove_from_cart?id={p['id']}' style='color:var(--danger); margin-right:10px;'>❌</a></span></div>"
                    total += p["price"]

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>سبد خرید</h2><br>{items_html if items_html else '<p>سبد خرید خالی است.</p>'}
                    <br><div style='display:flex; justify-content:space-between; align-items:center;'><h3>جمع: {total:,} تومان</h3></div>
                    {f'<a href="/checkout" class="btn" style="margin-top:15px;">ادامه و پرداخت</a>' if items_html else ''}
                </div></div>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/checkout":
            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'><div class='box'>
                    <h2>اطلاعات ارسال</h2><br>
                    <form method='POST' action='/pay'>
                        <input type='text' name='name' placeholder='نام و نام خانوادگی' required>
                        <input type='text' name='phone' placeholder='شماره تماس (فقط عدد)' required>
                        <textarea name='address' placeholder='آدرس کامل پستی (نام استان و شهر را حتماً بنویسید)' rows='3' required></textarea>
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
                    <form method='POST' action='/upload_receipt' enctype='multipart/form-data'>
                        <input type='file' name='receipt' accept='image/*' required style='background:#fff;'>
                        <input type='hidden' name='token' value='{token}'>
                        <button type='submit' class='btn'>ارسال رسید</button>
                    </form>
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
                    <form method='GET' action='/status'><input type='text' name='phone' placeholder='شماره تلفن خود را وارد کنید' required><button type='submit' class='btn'>مشاهده وضعیت</button></form>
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
                            <input type='text' name='phone' placeholder='شماره تلفن خود را وارد کنید' required>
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
                        <input type='text' name='msg' placeholder='پیام...' required style='flex:1;margin:0;'>
                        <button type='submit' class='btn' style='width:auto;'>ارسال</button>
                    </form>
                </div></div>
                <script>document.getElementById('chatBox').scrollTop = document.getElementById('chatBox').scrollHeight;</script>
            </body></html>"""
            self.send_html(html_code)

        elif path == "/chat_login":
            phone = query.get("phone", [""])[0]
            self.send_response(302)
            self.send_header("Location", "/chat")
            self.send_header("Set-Cookie", f"chat_id={phone}; Path=/")
            self.end_headers()

        elif path == "/admin":
            if "admin_auth=yes" not in self.headers.get("Cookie", ""):
                html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                    <div class='container' style='max-width:400px; margin-top:50px;'><div class='box'>
                        <h2 style='text-align:center;'>ورود مدیر</h2>
                        <form method='POST' action='/login'>
                            <input type='password' name='password' placeholder='رمز عبور' required>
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
                    cancel_form = f"<form method='GET' action='/admin/cancel/{o['id']}' style='margin-top:10px; display:flex; gap:10px;'><input type='text' name='reason' placeholder='دلیل لغو سفارش...' required style='margin:0;'><button type='submit' class='btn btn-danger' style='width:auto;'>لغو</button></form>"

                receipt_html = f"<div style='margin-top:10px;'><b>رسید پرداخت:</b><br><img src='{o['receipt']}' style='max-width:200px; border-radius:8px; border:1px solid #ccc; margin-top:5px;'></div>" if o.get("receipt") else "<p style='color:#888; margin-top:10px;'>رسیدی آپلود نشده است.</p>"

                # لیست محصولات سفارش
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
                        img_tag = f"<img src='{item.get('img','')}' style='width:40px; height:40px; object-fit:cover; border-radius:5px; margin-left:10px; vertical-align:middle;'>" if item.get("img") else ""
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

            # بخش چت‌ها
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
                                else f"<form method='POST' action='/admin/reply' style='display:flex; gap:10px; margin-top:10px;'><input type='hidden' name='idx' value='{c['id']}'><input type='text' name='reply' placeholder='پاسخ...' required style='margin:0;'><button type='submit' class='btn' style='width:auto; padding:8px 15px;'>ارسال</button></form>"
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

            # هشدار پر شدن دیتابیس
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
                    <p style='font-size:15px; margin:0;'>✅ فضای دیتابیس: {db_size_kb:.0f} کیلوبایت از ۱۰۲۴ کیلوبایت ({db_percent}%) — وضعیت خوب</p>
                </div>
                """

            html_code = f"""<html><head><meta name='viewport' content='width=device-width, initial-scale=1.0'>{CSS}</head><body>
                {get_header(st['shop_name'])}
                <div class='container'>
                    {warning_banner}
                    <div class='box'><h2>افزودن محصول</h2>
                        <form method='POST' action='/admin/add' enctype='multipart/form-data'>
                            <input type='text' name='name' placeholder='نام' required>
                            <input type='number' name='price' placeholder='قیمت' required>
                            <input type='number' name='stock' placeholder='موجودی' required>
                            <input type='text' name='desc' placeholder='توضیحات' required>
                            <select name='category'><option>مردانه</option><option>زنانه</option><option>بچه گانه</option><option>اکسسوری</option></select>
                            <input type='file' name='img' accept='image/*' required>
                            <button type='submit' class='btn'>افزودن</button>
                        </form><div style='margin-top:20px;'>{prods}</div>
                    </div>
                    <div class='box'><h2>سفارش‌ها</h2>{ords}</div>
                    <div class='box'><h2>💬 چت‌ها</h2>{chats_html}</div>
                    <div class='box'><h2>تنظیمات و تبلیغات</h2>
                        <form method='POST' action='/admin/settings' enctype='multipart/form-data'>
                            <input type='text' name='name' value='{html.escape(st['shop_name'])}' placeholder='نام فروشگاه'>
                            <input type='text' name='phone' value='{html.escape(st['phone'])}' placeholder='تلفن فروشگاه'>
                            <input type='text' name='address' value='{html.escape(st['address'])}' placeholder='آدرس فروشگاه'>
                            <input type='text' name='card' value='{html.escape(st['card'])}' placeholder='شماره کارت'>
                            <input type='text' name='owner' value='{html.escape(st['owner'])}' placeholder='نام صاحب کارت'>
                            <input type='number' name='pin' value='{st['post_in']}' placeholder='هزینه پست داخل استان'>
                            <input type='number' name='pout' value='{st['post_out']}' placeholder='هزینه پست خارج استان'>
                            <hr style='margin:20px 0; border:0; border-top:1px solid var(--border);'>
                            <input type='text' name='ad_text' value='{html.escape(st.get("ad_text", ""))}' placeholder='متن تبلیغات'>
                            <label style='display:block; margin-bottom:5px; font-size:14px;'>عکس تبلیغات:</label>
                            <input type='file' name='ad_img' accept='image/*'>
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
            if parse_qs(raw.decode()).get("password", [""])[0] == ADMIN_PASSWORD:
                self.send_response(302)
                self.send_header("Location", "/admin")
                self.send_header("Set-Cookie", "admin_auth=yes; Path=/")
                self.end_headers()
            else:
                self.send_html("<div class='box' style='text-align:center;'><h2 style='color:var(--danger)'>رمز اشتباه است!</h2><a href='/admin'>تلاش مجدد</a></div>")

        elif path == "/pay":
            data = parse_qs(raw.decode())
            phone = data.get("phone", [""])[0]
            if not phone.isdigit():
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! شماره تلفن باید فقط شامل عدد باشد.</h2><br><a href='/checkout'>بازگشت و اصلاح اطلاعات</a></body></html>")

            cart = json.loads(self.get_cookie("cart") or "[]")
            if not cart:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! سبد خرید شما خالی است.</h2><br><a href='/'>بازگشت به فروشگاه</a></body></html>")

            total = 0
            valid_cart = []
            for pid in cart:
                p = next((x for x in db["products"] if str(x["id"]) == pid), None)
                if p and p["stock"] > 0:
                    total += p["price"]
                    p["stock"] -= 1
                    valid_cart.append(pid)

            if total == 0:
                return self.send_html("<html><body style='text-align:center; padding:50px; font-family:Tahoma;'><h2 style='color:red;'>خطا! محصولات موجود در سبد شما موجود نیستند.</h2><br><a href='/cart'>بازگشت به سبد</a></body></html>")

            address = data["address"][0]
            post = calculate_post_price(address, db["settings"])

            token = uuid.uuid4().hex[:8]

            ordered_items = []
            product_count = {}
            for pid in valid_cart:
                product_count[pid] = product_count.get(pid, 0) + 1

            for pid, qty in product_count.items():
                p = next((x for x in db["products"] if str(x["id"]) == pid), None)
                if p:
                    ordered_items.append({
                        "id": p["id"],
                        "name": p["name"],
                        "price": p["price"],
                        "qty": qty,
                        "subtotal": p["price"] * qty,
                        "img": p.get("img", "")
                    })

            db["orders"].append({
                "id": int(time.time() * 1000),
                "token": token,
                "name": data["name"][0],
                "phone": phone,
                "address": address,
                "total": total + post,
                "items_total": total,
                "items": ordered_items,
                "product_ids": valid_cart,
                "city": "داخل استان" if post == db["settings"]["post_in"] else "خارج استان",
                "status": "در انتظار تایید",
                "receipt": "",
                "cancel_reason": ""
            })
            save_db(db)
            self.redirect(f"/pay_info?token={token}")

        elif path == "/upload_receipt":
            boundary = self.headers.get('Content-Type').split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            token, img_url = "", ""
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    img_url = upload_image_to_github(body.rstrip(b'\r\n'), max_dim=700, quality=60)
                elif b'name="token"' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    token = body.rstrip(b'\r\n').decode()

            for o in db["orders"]:
                if o["token"] == token:
                    o["receipt"] = img_url
            save_db(db)

            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "cart=; Max-Age=0; Path=/")
            self.end_headers()

        elif path == "/send_chat":
            user_id = self.get_cookie("chat_id")
            data = parse_qs(raw.decode())
            db["chats"].append({
                "id": int(time.time() * 1000),
                "user_id": user_id,
                "msg": data["msg"][0],
                "reply": ""
            })
            save_db(db)
            self.redirect("/chat")

        elif path == "/admin/add":
            boundary = self.headers.get('Content-Type').split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            fd, img_url = {}, ""
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    img_url = upload_image_to_github(body.rstrip(b'\r\n'), max_dim=900, quality=75)
                elif b'name="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    fd[h.split(b'name="')[1].split(b'"')[0].decode()] = body.rstrip(b'\r\n').decode('utf-8', errors='ignore')

            try:
                price = int(fd.get("price", 0))
            except:
                price = 0
            try:
                stock = int(fd.get("stock", 0))
            except:
                stock = 0

            nid = int(time.time() * 1000)
            db["products"].append({
                "id": nid,
                "name": fd.get("name"),
                "desc_text": fd.get("desc"),
                "price": price,
                "stock": stock,
                "category": fd.get("category"),
                "img": img_url
            })
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/settings":
            boundary = self.headers.get('Content-Type').split("boundary=")[1].encode()
            parts = raw.split(b'--' + boundary)
            fd, img_url = {}, ""
            for x in parts:
                if b'filename="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    if body.strip():
                        img_url = upload_image_to_github(body.rstrip(b'\r\n'), max_dim=900, quality=75)
                elif b'name="' in x:
                    h, _, body = x.partition(b'\r\n\r\n')
                    fd[h.split(b'name="')[1].split(b'"')[0].decode()] = body.rstrip(b'\r\n').decode('utf-8', errors='ignore')

            db["settings"]["shop_name"] = fd.get("name", db["settings"]["shop_name"])
            db["settings"]["phone"] = fd.get("phone", db["settings"]["phone"])
            db["settings"]["address"] = fd.get("address", db["settings"]["address"])
            db["settings"]["card"] = fd.get("card", db["settings"]["card"])
            db["settings"]["owner"] = fd.get("owner", db["settings"]["owner"])

            try:
                db["settings"]["post_in"] = int(fd.get("pin", db["settings"]["post_in"]))
            except:
                pass
            try:
                db["settings"]["post_out"] = int(fd.get("pout", db["settings"]["post_out"]))
            except:
                pass

            db["settings"]["ad_text"] = fd.get("ad_text", "")
            if img_url:
                db["settings"]["ad_img"] = img_url
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/delete_ad":
            db["settings"]["ad_text"] = ""
            db["settings"]["ad_img"] = ""
            save_db(db)
            self.redirect("/admin")

        elif path == "/admin/reply":
            data = parse_qs(raw.decode())
            idx = int(data.get("idx", ["0"])[0])
            for c in db["chats"]:
                if c["id"] == idx:
                    c["reply"] = data.get("reply", [""])[0]
            save_db(db)
            self.redirect("/admin")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"Server running on port {port}")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
