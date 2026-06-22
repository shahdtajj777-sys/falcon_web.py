# =========================================================================
# 🦅 Falcon Trade Pro - MEXC Edition
# نظام تداول آلي متكامل مع لوحة تحكم ويب
# =========================================================================

from flask import Flask, render_template_string, request, redirect, jsonify, session, url_for
import json
import os
import hashlib
import secrets
import ccxt
import requests
import pandas as pd
import numpy as np
import threading
import time
import datetime
import schedule
import warnings
warnings.filterwarnings('ignore')

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)

CONFIG_FILE = "bot_config.json"
USERS_FILE = "users.json"
JOURNAL_FILE = "journal.json"
BACKUP_FILE = "backup.pkl"

# =========================================================================
# دوال مساعدة
# =========================================================================
def load_json(path, default={}):
    if os.path.exists(path):
        with open(path, 'r') as f:
            return json.load(f)
    return default

def save_json(path, data):
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

# =========================================================================
# CSS
# =========================================================================
CSS = '''
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Cairo',sans-serif;background:#0a0e17;color:#e0e0e0;min-height:100vh}
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;900&display=swap');
.app{max-width:480px;margin:0 auto;padding:10px}
.card{background:#141b2d;border:1px solid #1e2a3a;border-radius:14px;padding:16px;margin-bottom:12px}
.gold{color:#d4a017}
.btn{display:block;width:100%;padding:12px;border-radius:10px;border:none;font-family:'Cairo';font-size:14px;font-weight:700;cursor:pointer;margin:4px 0;text-align:center;text-decoration:none}
.btn-gold{background:linear-gradient(135deg,#d4a017,#b8860b);color:#0a0e17}
.btn-outline{background:transparent;border:2px solid #d4a017;color:#d4a017}
.btn-green{background:#00c853;color:#fff}
.btn-red{background:#ff5252;color:#fff}
.btn-sm{padding:8px 14px;font-size:12px;width:auto;display:inline-block}
input,select{width:100%;padding:12px;border-radius:10px;border:1px solid #1e2a3a;background:#0d1117;color:#e0e0e0;font-family:'Cairo';font-size:14px;margin-bottom:8px}
input:focus{border-color:#d4a017;outline:none}
label{color:#aaa;font-size:12px;margin-top:8px;display:block}
.row{display:flex;align-items:center;justify-content:space-between;padding:8px 0}
.nav{position:fixed;bottom:0;left:0;right:0;background:#141b2d;border-top:2px solid #d4a017;display:flex;justify-content:space-around;padding:8px 0;max-width:480px;margin:0 auto;z-index:999}
.nav a{color:#666;text-decoration:none;font-size:10px;text-align:center}
.nav a.active,.nav a:hover{color:#d4a017}
.nav .icon{font-size:20px;display:block}
.content{padding-bottom:80px}
.stat-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.stat-grid4{display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:6px}
.stat{background:#0d1117;border-radius:10px;padding:10px;text-align:center;border:1px solid #1e2a3a}
.stat .v{color:#d4a017;font-size:18px;font-weight:900}
.stat .l{color:#777;font-size:10px}
.pulse{display:inline-block;width:10px;height:10px;border-radius:50%;margin-left:5px;animation:pulse 2s infinite}
.pg{background:#00c853}
.pr{background:#ff5252}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:0.3}}
.badge{background:#d4a017;color:#0a0e17;padding:2px 8px;border-radius:12px;font-size:10px;font-weight:700}
table{width:100%;border-collapse:collapse;font-size:12px}
th{color:#d4a017;padding:8px 4px;border-bottom:1px solid #1e2a3a}
td{padding:8px 4px;border-bottom:1px solid #1e2a3a}
.alert{padding:10px;border-radius:8px;margin:8px 0;font-size:13px}
.alert-ok{background:#0d2818;color:#00c853;border:1px solid #00c853}
.alert-err{background:#280d0d;color:#ff5252;border:1px solid #ff5252}
.logo{text-align:center;padding:20px 0 10px}
.logo h1{color:#d4a017;font-size:22px}
.logo span{font-size:40px}
'''

# =========================================================================
# بوت التداول (مبسط)
# =========================================================================
class TradingBot:
    def __init__(self):
        self.running = False
        self.connector = None
        self.watchlist = ['BTC/USDT','ETH/USDT','SOL/USDT','AVAX/USDT','ARB/USDT','APT/USDT']
        self.open_positions = {}
        self.daily_profit = 0
        self.cycle = 0
        self.journal = []
        self.risk = {'max_daily_loss':0.05,'consecutive_losses':0,'fear':0}
        self.night = False
    
    def connect(self, api_key, secret_key):
        try:
            self.connector = ccxt.mexc({
                'apiKey': api_key,
                'secret': secret_key,
                'enableRateLimit': True,
                'options': {'defaultType': 'spot'}
            })
            self.connector.load_markets()
            return True, "تم الاتصال"
        except Exception as e:
            return False, str(e)
    
    def get_balance(self):
        if not self.connector: return 0
        try:
            return self.connector.fetch_balance()['free'].get('USDT',0)
        except:
            return 0
    
    def scan(self, symbols):
        results = {}
        for s in symbols:
            try:
                df = self.connector.fetch_ohlcv(s, '5m', 50)
                if df and len(df) > 0:
                    close = [c[4] for c in df]
                    rsi = self._rsi(close, 14)
                    results[s] = {'price':close[-1],'rsi':round(rsi[-1],1),'change':round((close[-1]-close[-6])/close[-6]*100,1) if len(close)>=6 else 0}
                time.sleep(0.1)
            except:
                pass
        return results
    
    def _rsi(self, prices, period):
        deltas = np.diff(prices)
        gains = np.where(deltas>0,deltas,0)
        losses = np.where(deltas<0,-deltas,0)
        avg_gain = pd.Series(gains).rolling(period).mean()
        avg_loss = pd.Series(losses).rolling(period).mean()
        rs = avg_gain / avg_loss
        return (100 - (100/(1+rs))).tolist()
    
    def decide(self, symbol, data, is_new=False):
        if len(self.open_positions) >= 5: return 'HOLD',{}
        if symbol in self.open_positions: return 'HOLD',{}
        rsi = data.get('rsi',50)
        change = data.get('change',0)
        if is_new and change > 3: return 'BUY_NEW',{'tp':0.25,'sl':0.08}
        if rsi < 30 and change < -2: return 'BUY',{'tp':0.10,'sl':0.05}
        if rsi < 35: return 'BUY_MOMENTUM',{'tp':0.08,'sl':0.04}
        return 'HOLD',{}
    
    def buy(self, symbol, amount_usdt):
        if not self.connector: return None
        try:
            ticker = self.connector.fetch_ticker(symbol)
            price = ticker['last']
            qty = amount_usdt / price
            self.connector.create_market_buy_order(symbol, qty)
            self.open_positions[symbol] = {'entry':price,'qty':qty,'time':datetime.datetime.now()}
            return price
        except:
            return None
    
    def sell(self, symbol):
        if symbol not in self.open_positions: return None
        try:
            pos = self.open_positions[symbol]
            self.connector.create_market_sell_order(symbol, pos['qty'])
            del self.open_positions[symbol]
            return True
        except:
            return None
    
    def run_cycle(self):
        if not self.running or not self.connector: return
        self.cycle += 1
        data = self.scan(self.watchlist)
        for sym in list(self.open_positions.keys()):
            if sym in data:
                cp = data[sym]['price']
                entry = self.open_positions[sym]['entry']
                pnl = (cp - entry) / entry
                if pnl > 0.10 or pnl < -0.05:
                    self.sell(sym)
        for sym in self.watchlist:
            if sym in self.open_positions or sym not in data: continue
            decision, params = self.decide(sym, data[sym])
            if decision != 'HOLD':
                self.buy(sym, 50)
        if self.cycle % 12 == 0:
            self.daily_profit = self.get_balance() - 1000

bot = TradingBot()

def bot_loop():
    while True:
        if bot.running:
            bot.run_cycle()
        time.sleep(60)

threading.Thread(target=bot_loop, daemon=True).start()

# =========================================================================
# الصفحات
# =========================================================================
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email','')
        pw = hash_pw(request.form.get('password',''))
        users = load_json(USERS_FILE)
        if email in users and users[email]['password'] == pw:
            session['user'] = email
            return redirect('/')
        return render_template_string(LOGIN_HTML, error="خطأ في البريد أو كلمة المرور")
    return render_template_string(LOGIN_HTML, error=None)

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email','')
        pw = request.form.get('password','')
        if not email or not pw:
            return render_template_string(REGISTER_HTML, error="كل الحقول مطلوبة")
        users = load_json(USERS_FILE)
        if email in users:
            return render_template_string(REGISTER_HTML, error="البريد مسجل مسبقاً")
        users[email] = {'email':email,'password':hash_pw(pw),'phone':request.form.get('phone',''),'ref':secrets.token_hex(4),'balance':0,'created':str(datetime.datetime.now())}
        save_json(USERS_FILE, users)
        session['user'] = email
        return redirect('/')
    return render_template_string(REGISTER_HTML, error=None)

@app.route('/logout')
def logout():
    session.pop('user',None)
    return redirect('/login')

@app.route('/')
def dashboard():
    if 'user' not in session: return redirect('/login')
    cfg = load_json(CONFIG_FILE)
    return render_template_string(DASH_HTML, user=session['user'], bot=bot, cfg=cfg)

@app.route('/wallet')
def wallet():
    if 'user' not in session: return redirect('/login')
    return render_template_string(WALLET_HTML, user=session['user'])

@app.route('/bots')
def bots_page():
    if 'user' not in session: return redirect('/login')
    return render_template_string(BOTS_HTML, bot=bot)

@app.route('/affiliate')
def affiliate():
    if 'user' not in session: return redirect('/login')
    users = load_json(USERS_FILE)
    u = users.get(session['user'],{})
    return render_template_string(AFFILIATE_HTML, user=session['user'], ref=u.get('ref',''))

@app.route('/settings', methods=['GET','POST'])
def settings():
    if 'user' not in session: return redirect('/login')
    cfg = load_json(CONFIG_FILE)
    msg = None
    if request.method == 'POST':
        cfg['mexc_api'] = request.form.get('mexc_api','')
        cfg['mexc_secret'] = request.form.get('mexc_secret','')
        cfg['telegram_token'] = request.form.get('telegram_token','')
        cfg['telegram_chat'] = request.form.get('telegram_chat','')
        cfg['capital'] = request.form.get('capital','1000')
        cfg['trade_amount'] = request.form.get('trade_amount','100')
        cfg['max_positions'] = request.form.get('max_positions','5')
        save_json(CONFIG_FILE, cfg)
        msg = "تم الحفظ"
    return render_template_string(SETTINGS_HTML, cfg=cfg, msg=msg, user=session['user'])

@app.route('/connect_mexc', methods=['POST'])
def connect_mexc():
    api = request.form.get('api','')
    secret = request.form.get('secret','')
    ok, msg = bot.connect(api, secret)
    if ok:
        cfg = load_json(CONFIG_FILE)
        cfg['mexc_api'] = api
        cfg['mexc_secret'] = secret
        save_json(CONFIG_FILE, cfg)
    return jsonify({'ok':ok,'msg':msg})

@app.route('/toggle', methods=['POST'])
def toggle():
    bot.running = not bot.running
    return jsonify({'running':bot.running})

@app.route('/status')
def status():
    return jsonify({
        'running':bot.running,
        'positions':len(bot.open_positions),
        'profit':round(bot.daily_profit,2),
        'balance':round(bot.get_balance(),2)
    })

# =========================================================================
# HTML Pages
# =========================================================================
LOGIN_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>تسجيل الدخول</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app" style="padding-top:60px"><div class="logo"><span>🦅</span><h1>Falcon Trade Pro</h1></div><div class="card"><h3 class="gold" style="text-align:center">تسجيل الدخول</h3>{% if error %}<div class="alert alert-err">{{error}}</div>{% endif %}<form method="POST"><label>البريد</label><input type="email" name="email" required><label>كلمة المرور</label><input type="password" name="password" required><button class="btn btn-gold" type="submit">دخول</button></form><p style="text-align:center;margin-top:12px;font-size:13px">ليس لديك حساب؟ <a href="/register" class="gold">سجل الآن</a></p></div></div></body></html>'''

REGISTER_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>تسجيل</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app" style="padding-top:40px"><div class="logo"><span>🦅</span><h1>انضم إلى Falcon Trade</h1></div><div class="card"><h3 class="gold" style="text-align:center">إنشاء حساب</h3>{% if error %}<div class="alert alert-err">{{error}}</div>{% endif %}<form method="POST"><label>البريد</label><input type="email" name="email" required><label>رقم الهاتف</label><input type="tel" name="phone"><label>كلمة المرور</label><input type="password" name="password" required><button class="btn btn-gold" type="submit">إنشاء حساب</button></form><p style="text-align:center;margin-top:12px;font-size:13px">لديك حساب؟ <a href="/login" class="gold">سجل دخول</a></p></div></div></body></html>'''

DASH_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>Falcon Trade Pro</title><link rel="manifest" href="/manifest.json"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black"><meta name="apple-mobile-web-app-title" content="Falcon Trade"><style>'''+CSS+'''</style></head><body><div class="app"><div class="content"><div class="logo"><span>🦅</span><h1>Falcon Trade Pro</h1><p style="color:#888;font-size:12px">مرحباً، {{user}}</p></div><div class="card"><div class="row"><span>⚡ حالة البوت</span><span>{% if bot.running %}<span class="pulse pg"></span> <span style="color:#00c853">يعمل</span>{% else %}<span class="pulse pr"></span> <span style="color:#ff5252">متوقف</span>{% endif %}</span></div><button class="btn {% if bot.running %}btn-red{% else %}btn-green{% endif %}" onclick="fetch('/toggle',{method:'POST'}).then(r=>r.json()).then(d=>location.reload())">{{ '⏹ إيقاف' if bot.running else '▶️ تشغيل' }}</button></div><div class="stat-grid4"><div class="stat"><div class="v">${{bot.get_balance()|round}}</div><div class="l">الرصيد</div></div><div class="stat"><div class="v" style="color:#00c853">+${{bot.daily_profit|round}}</div><div class="l">أرباح اليوم</div></div><div class="stat"><div class="v">{{bot.open_positions|length}}</div><div class="l">صفقات</div></div><div class="stat"><div class="v">5</div><div class="l">استراتيجيات</div></div></div><div class="card"><h3 class="gold">📊 آخر الصفقات</h3><table><tr><th>العملة</th><th>الدخول</th><th>الحالة</th></tr>{% for s,p in bot.open_positions.items() %}<tr><td>{{s}}</td><td>${{p.entry}}</td><td><span class="pulse pg"></span> مفتوح</td></tr>{% else %}<tr><td colspan="3" style="text-align:center;color:#666">لا توجد صفقات مفتوحة</td></tr>{% endfor %}</table></div></div><div class="nav"><a href="/" class="active"><span class="icon">🏠</span>الرئيسية</a><a href="/wallet"><span class="icon">💰</span>المحفظة</a><a href="/bots"><span class="icon">🤖</span>البوتات</a><a href="/affiliate"><span class="icon">👥</span>التسويق</a><a href="/settings"><span class="icon">⚙️</span>الإعدادات</a></div></div></body></html>'''

WALLET_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>المحفظة</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app"><div class="content"><div class="logo"><h1 class="gold">💰 المحفظة</h1></div><div class="card" style="text-align:center"><p style="color:#888">الرصيد الإجمالي</p><h2 class="gold" style="font-size:32px">$1,250.00</h2></div><div class="stat-grid"><div class="stat"><div class="v gold">$1,000</div><div class="l">محفظة التداول</div></div><div class="stat"><div class="v" style="color:#00c853">$250</div><div class="l">محفظة الأرباح</div></div></div><div class="card"><h3 class="gold">📥 إيداع</h3><p style="font-size:11px;color:#888">عنوان USDT:</p><input value="0x1234...abcd" readonly style="font-size:10px"><button class="btn btn-outline btn-sm" onclick="navigator.clipboard.writeText('0x1234...abcd')">📋 نسخ</button></div><div class="card"><h3 class="gold">📤 سحب</h3><input type="number" placeholder="المبلغ"><input placeholder="عنوان USDT"><button class="btn btn-gold">تأكيد السحب</button></div></div><div class="nav"><a href="/">🏠<br>الرئيسية</a><a href="/wallet" class="active">💰<br>المحفظة</a><a href="/bots">🤖<br>البوتات</a><a href="/affiliate">👥<br>التسويق</a><a href="/settings">⚙️<br>الإعدادات</a></div></div></body></html>'''

BOTS_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>البوتات</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app"><div class="content"><div class="logo"><h1 class="gold">🤖 إدارة البوتات</h1></div><div class="card"><div class="row"><span>الحالة</span><span>{% if bot.running %}<span class="pulse pg"></span> يعمل{% else %}<span class="pulse pr"></span> متوقف{% endif %}</span></div><button class="btn {% if bot.running %}btn-red{% else %}btn-green{% endif %}" onclick="fetch('/toggle',{method:'POST'}).then(r=>r.json()).then(d=>location.reload())">{{ '⏹ إيقاف' if bot.running else '▶️ تشغيل' }}</button></div><div class="card"><h3 class="gold">🎯 الاستراتيجيات</h3><div class="row"><span>📉 تشبع بيعي RSI</span><span class="badge">نشط</span></div><div class="row"><span>📈 زخم صاعد</span><span class="badge">نشط</span></div><div class="row"><span>🆕 عملات جديدة</span><span class="badge">نشط</span></div><div class="row"><span>💎 صفقات خاطئة</span><span class="badge">نشط</span></div><div class="row"><span>🛡️ حماية انهيار</span><span class="badge">نشط</span></div></div><div class="card"><h3 class="gold">📊 إعدادات</h3><label>رأس المال</label><input value="1000" type="number"><label>حجم الصفقة</label><input value="100" type="number"><label>أقصى صفقات</label><input value="5" type="number"><button class="btn btn-gold">💾 حفظ</button></div></div><div class="nav"><a href="/">🏠<br>الرئيسية</a><a href="/wallet">💰<br>المحفظة</a><a href="/bots" class="active">🤖<br>البوتات</a><a href="/affiliate">👥<br>التسويق</a><a href="/settings">⚙️<br>الإعدادات</a></div></div></body></html>'''

AFFILIATE_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>التسويق</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app"><div class="content"><div class="logo"><h1 class="gold">👥 التسويق بالعمولة</h1><p style="color:#888;font-size:12px">ادعُ أصدقاءك واربح 10%</p></div><div class="card" style="text-align:center"><p style="color:#888;font-size:12px">رابط الإحالة:</p><input value="https://falcon-bot-rgwx.onrender.com/register?ref={{ref}}" readonly style="font-size:10px;text-align:center"><button class="btn btn-gold btn-sm" onclick="navigator.clipboard.writeText('https://falcon-bot-rgwx.onrender.com/register?ref={{ref}}')">📋 نسخ الرابط</button></div><div class="stat-grid"><div class="stat"><div class="v gold">12</div><div class="l">مسجل برابطك</div></div><div class="stat"><div class="v" style="color:#00c853">$85</div><div class="l">عمولاتك</div></div></div><div class="card"><h3 class="gold">📱 شارك</h3><button class="btn btn-outline btn-sm" style="background:#25D366;color:#fff;border-color:#25D366">📱 واتساب</button><button class="btn btn-outline btn-sm" style="background:#0088cc;color:#fff;border-color:#0088cc">✈️ تيليجرام</button><button class="btn btn-outline btn-sm" style="background:#1DA1F2;color:#fff;border-color:#1DA1F2">🐦 تويتر</button></div></div><div class="nav"><a href="/">🏠<br>الرئيسية</a><a href="/wallet">💰<br>المحفظة</a><a href="/bots">🤖<br>البوتات</a><a href="/affiliate" class="active">👥<br>التسويق</a><a href="/settings">⚙️<br>الإعدادات</a></div></div></body></html>'''

SETTINGS_HTML = '''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>الإعدادات</title><link rel="manifest" href="/manifest.json"><style>'''+CSS+'''</style></head><body><div class="app"><div class="content"><div class="logo"><h1 class="gold">⚙️ الإعدادات</h1></div>{% if msg %}<div class="alert alert-ok">{{msg}}</div>{% endif %}<form method="POST"><div class="card"><h3 class="gold">🔗 ربط MEXC</h3><label>مفتاح API</label><input name="mexc_api" value="{{cfg.get('mexc_api','')}}" placeholder="mx0vgl..."><label>المفتاح السري</label><input name="mexc_secret" value="{{cfg.get('mexc_secret','')}}" type="password" placeholder="••••••"><button type="button" class="btn btn-outline btn-sm" onclick="connectMexc()">🔍 اختبار الاتصال</button><div id="mexc_result"></div></div><div class="card"><h3 class="gold">📱 تيليجرام</h3><label>توكن البوت</label><input name="telegram_token" value="{{cfg.get('telegram_token','')}}"><label>Chat ID</label><input name="telegram_chat" value="{{cfg.get('telegram_chat','')}}"></div><div class="card"><h3 class="gold">👤 الملف الشخصي</h3><label>البريد</label><input value="{{user}}" readonly><label>رقم الهاتف</label><input name="phone" placeholder="05xxxxxxxx"></div><button type="submit" class="btn btn-gold">💾 حفظ</button></form><a href="/logout" class="btn btn-red" style="margin-top:10px">🚪 تسجيل الخروج</a></div><div class="nav"><a href="/">🏠<br>الرئيسية</a><a href="/wallet">💰<br>المحفظة</a><a href="/bots">🤖<br>البوتات</a><a href="/affiliate">👥<br>التسويق</a><a href="/settings" class="active">⚙️<br>الإعدادات</a></div></div><script>function connectMexc(){var api=document.querySelector('[name=mexc_api]').value;var sec=document.querySelector('[name=mexc_secret]').value;var d=document.getElementById('mexc_result');d.innerHTML='<div class="alert">جاري الاختبار...</div>';var fd=new FormData();fd.append('api',api);fd.append('secret',sec);fetch('/connect_mexc',{method:'POST',body:fd}).then(r=>r.json()).then(r=>{d.innerHTML='<div class="alert '+(r.ok?'alert-ok':'alert-err')+'">'+r.msg+'</div>';if(r.ok){location.reload()}})}</script></body></html>'''

# =========================================================================
# التشغيل
# =========================================================================
if __name__ == '__main__':
    print("\n🦅 Falcon Trade Pro - MEXC Edition")
    app.run(host='0.0.0.0', port=5000, debug=False)
