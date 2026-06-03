from flask import Flask, render_template, request, jsonify, session
import sqlite3, requests, os
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'weather_secret_2024'
DB = 'weather.db'

# ── CONFIG ─────────────────────────────────────────────────
# Get your FREE API key at: https://openweathermap.org/api
API_KEY = os.getenv('WEATHER_API_KEY', 'ed3c3722ddaf63e8a41660098b661f99')
BASE_URL = 'https://api.openweathermap.org/data/2.5'
GEO_URL  = 'https://api.openweathermap.org/geo/1.0'

# ── DATABASE ───────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    db = get_db()
    db.executescript('''
        CREATE TABLE IF NOT EXISTS searches (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            city      TEXT NOT NULL,
            country   TEXT,
            lat       REAL,
            lon       REAL,
            temp      REAL,
            feels     REAL,
            humidity  INTEGER,
            wind      REAL,
            desc      TEXT,
            icon      TEXT,
            searched_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS favorites (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            city    TEXT NOT NULL UNIQUE,
            country TEXT,
            lat     REAL,
            lon     REAL,
            added_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    db.commit()
    db.close()

def save_search(data):
    db = get_db()
    db.execute('''INSERT INTO searches
        (city,country,lat,lon,temp,feels,humidity,wind,desc,icon)
        VALUES (?,?,?,?,?,?,?,?,?,?)''',
        (data['city'], data['country'], data['lat'], data['lon'],
         data['temp'], data['feels'], data['humidity'],
         data['wind'], data['desc'], data['icon']))
    db.commit()
    db.close()

# ── WEATHER API ─────────────────────────────────────────────
def get_weather(city=None, lat=None, lon=None):
    try:
        # Get coordinates first if city name
        if city and not lat:
            geo = requests.get(f'{GEO_URL}/direct?q={city}&limit=1&appid={API_KEY}', timeout=5).json()
            if not geo:
                return None, 'City not found'
            lat, lon = geo[0]['lat'], geo[0]['lon']
            city = geo[0].get('name', city)
            country = geo[0].get('country', '')
        else:
            city = city or 'Unknown'
            country = ''

        # Current weather
        curr = requests.get(
            f'{BASE_URL}/weather?lat={lat}&lon={lon}&appid={API_KEY}&units=metric', timeout=5
        ).json()

        # 5-day forecast
        fore = requests.get(
            f'{BASE_URL}/forecast?lat={lat}&lon={lon}&appid={API_KEY}&units=metric&cnt=40', timeout=5
        ).json()

        if curr.get('cod') != 200:
            return None, curr.get('message', 'API error')

        # Process forecast — one per day
        days = {}
        for item in fore.get('list', []):
            date = item['dt_txt'].split(' ')[0]
            if date not in days and date != datetime.now().strftime('%Y-%m-%d'):
                days[date] = {
                    'date': datetime.strptime(date, '%Y-%m-%d').strftime('%a, %b %d'),
                    'temp_max': item['main']['temp_max'],
                    'temp_min': item['main']['temp_min'],
                    'desc': item['weather'][0]['description'].title(),
                    'icon': item['weather'][0]['icon'],
                    'humidity': item['main']['humidity'],
                    'wind': round(item['wind']['speed'] * 3.6, 1),
                }
            if len(days) == 5:
                break

        result = {
            'city':     curr.get('name', city),
            'country':  curr['sys'].get('country', country),
            'lat':      lat,
            'lon':      lon,
            'temp':     round(curr['main']['temp'], 1),
            'feels':    round(curr['main']['feels_like'], 1),
            'temp_min': round(curr['main']['temp_min'], 1),
            'temp_max': round(curr['main']['temp_max'], 1),
            'humidity': curr['main']['humidity'],
            'wind':     round(curr['wind']['speed'] * 3.6, 1),
            'pressure': curr['main']['pressure'],
            'visibility': round(curr.get('visibility', 0) / 1000, 1),
            'desc':     curr['weather'][0]['description'].title(),
            'icon':     curr['weather'][0]['icon'],
            'sunrise':  datetime.fromtimestamp(curr['sys']['sunrise']).strftime('%H:%M'),
            'sunset':   datetime.fromtimestamp(curr['sys']['sunset']).strftime('%H:%M'),
            'forecast': list(days.values()),
            'time':     datetime.now().strftime('%A, %B %d · %H:%M'),
        }
        return result, None
    except requests.exceptions.ConnectionError:
        return None, 'Cannot connect to weather service. Check your internet connection.'
    except requests.exceptions.Timeout:
        return None, 'Request timed out. The server is slow — please try again.'
    except requests.exceptions.HTTPError as e:
        return None, f'API error: {str(e)}'
    except KeyError as e:
        return None, f'Unexpected API response. Key missing: {str(e)}'
    except Exception as e:
        return None, f'Error: {str(e)}'

# ── ROUTES ─────────────────────────────────────────────────
@app.route('/')
def home():
    return render_template('index.html')

@app.route('/api/weather', methods=['POST'])
def weather():
    d = request.json
    city = d.get('city', '').strip()
    lat  = d.get('lat')
    lon  = d.get('lon')
    if not city and not lat:
        return jsonify({'success': False, 'error': 'Please enter a city name'})
    if API_KEY in ('YOUR_API_KEY_HERE', '', None):
        return jsonify({'success': False, 'error': 'API key not set. Please add your OpenWeatherMap key in app.py'})
    data, err = get_weather(city=city, lat=lat, lon=lon)
    if err:
        return jsonify({'success': False, 'error': err})
    save_search(data)
    return jsonify({'success': True, 'data': data})

@app.route('/api/history', methods=['GET'])
def history():
    db = get_db()
    rows = db.execute(
        'SELECT city, country, temp, desc, icon, searched_at FROM searches ORDER BY id DESC LIMIT 10'
    ).fetchall()
    db.close()
    return jsonify({'history': [dict(r) for r in rows]})

@app.route('/api/favorites', methods=['GET'])
def get_favorites():
    db = get_db()
    rows = db.execute('SELECT * FROM favorites ORDER BY added_at DESC').fetchall()
    db.close()
    return jsonify({'favorites': [dict(r) for r in rows]})

@app.route('/api/favorites/add', methods=['POST'])
def add_favorite():
    d = request.json
    db = get_db()
    try:
        db.execute('INSERT INTO favorites (city,country,lat,lon) VALUES (?,?,?,?)',
                   (d['city'], d['country'], d['lat'], d['lon']))
        db.commit()
        return jsonify({'success': True})
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'error': 'Already in favorites'})
    finally:
        db.close()

@app.route('/api/favorites/remove', methods=['POST'])
def remove_favorite():
    d = request.json
    db = get_db()
    db.execute('DELETE FROM favorites WHERE city=?', (d['city'],))
    db.commit()
    db.close()
    return jsonify({'success': True})

@app.route('/api/stats', methods=['GET'])
def stats():
    db = get_db()
    total   = db.execute('SELECT COUNT(*) FROM searches').fetchone()[0]
    top     = db.execute('SELECT city, COUNT(*) as c FROM searches GROUP BY city ORDER BY c DESC LIMIT 5').fetchall()
    avg_temp = db.execute('SELECT AVG(temp) FROM searches').fetchone()[0]
    db.close()
    return jsonify({
        'total_searches': total,
        'top_cities': [dict(r) for r in top],
        'avg_temp': round(avg_temp, 1) if avg_temp else 0
    })

if __name__ == '__main__':
    init_db()
    print('\n🌤  Weather App running at http://localhost:5000')
    print('⚠  Set your API key: export WEATHER_API_KEY=your_key_here')
    print('🔑  Get free key at: https://openweathermap.org/api\n')
    app.run(debug=True, port=5000)
