from flask import Flask, render_template, request, jsonify, send_from_directory, session, redirect, url_for
from datetime import datetime
import requests
import csv
from io import StringIO

app = Flask(__name__, static_folder='static')

# Импортируем конфигурацию
try:
    from config import GOOGLE_SHEETS_URL, SECRET_KEY
except ImportError:
    GOOGLE_SHEETS_URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vYOUR_SHEET_ID/pub?output=csv'
    SECRET_KEY = 'default-key'

app.secret_key = SECRET_KEY

# ========== ЗАГРУЗКА ДАННЫХ ИЗ GOOGLE SHEETS ==========

def load_data_from_google():
    """Загрузка данных из Google Sheets"""
    try:
        print("\n" + "="*60)
        print("ЗАГРУЗКА ДАННЫХ ИЗ GOOGLE SHEETS")
        print("="*60)
        
        response = requests.get(GOOGLE_SHEETS_URL, timeout=30)
        response.encoding = 'utf-8'
        
        if response.status_code != 200:
            print(f"❌ Ошибка HTTP: {response.status_code}")
            return None
        
        # Парсим CSV
        csv_data = StringIO(response.text)
        reader = csv.reader(csv_data)
        
        # Собираем все строки
        rows = []
        for row in reader:
            if row and any(cell.strip() for cell in row):
                clean_row = [cell.strip() for cell in row]
                rows.append(clean_row)
        
        print(f"✅ Загружено строк: {len(rows)}")
        
        # Показываем первые строки для отладки
        if rows:
            print(f"Заголовки: {rows[0]}")
            for i, row in enumerate(rows[1:6], 1):
                print(f"  Строка {i}: {row}")
        
        return rows
        
    except Exception as e:
        print(f"❌ Ошибка загрузки: {e}")
        return None

def parse_kpi_and_projects(rows):
    """Парсинг данных с разделением на KPI и проекты"""
    kpi_data = {}
    projects_data = {}
    
    if not rows:
        return kpi_data, projects_data
    
    # Пропускаем заголовок, если он есть
    start_row = 0
    if rows and rows[0][0].lower() in ['тип', 'type']:
        start_row = 1
    
    for row in rows[start_row:]:
        if len(row) < 4:
            continue
        
        data_type = row[0].strip().lower() if row[0] else ""
        section = row[1].strip() if len(row) > 1 else ""
        metric = row[2].strip() if len(row) > 2 else ""
        value = row[3].strip() if len(row) > 3 else "0"
        parent = row[4].strip() if len(row) > 4 else ""
        
        if not data_type or not section or not metric:
            continue
        
        # ========== ПАРСИНГ KPI ==========
        if data_type == 'kpi':
            # Создаем секцию если её нет
            if section not in kpi_data:
                kpi_data[section] = {}
            
            # Если есть родительский показатель
            if parent:
                # Добавляем как подпункт (В работе, KPI)
                parent_metric = parent
                sub_metric = metric
                key = f"{parent_metric} ({sub_metric})"
                kpi_data[section][key] = value
            else:
                # Основной показатель
                kpi_data[section][metric] = value
        
        # ========== ПАРСИНГ ПРОЕКТОВ ==========
        elif data_type == 'project':
            # Создаем проект если его нет
            if section not in projects_data:
                projects_data[section] = {
                    'periods': {
                        '2026': {
                            'summary': {},
                            'details': {}
                        }
                    },
                    'tracked_metrics': [],
                    'dashboard': f'/project/{section}/2026'
                }
            
            # Добавляем показатель
            projects_data[section]['periods']['2026']['summary'][metric] = value
    
    return kpi_data, projects_data

def load_data():
    """Основная функция загрузки данных"""
    rows = load_data_from_google()
    
    if not rows:
        print("\n❌ НЕ УДАЛОСЬ ЗАГРУЗИТЬ ДАННЫЕ")
        return {
            "last_update": datetime.now().strftime("%d.%m.%Y %H:%M") + " (ошибка)",
            "kpi": {},
            "projects": {}
        }
    
    kpi_data, projects_data = parse_kpi_and_projects(rows)
    
    print(f"\n✅ ЗАГРУЖЕНО:")
    print(f"  📊 KPI: {len(kpi_data)} секций")
    for section, metrics in kpi_data.items():
        print(f"     • {section}: {len(metrics)} показателей")
    
    print(f"  📁 Проекты: {len(projects_data)}")
    for project, data in projects_data.items():
        metrics_count = len(data['periods']['2026']['summary'])
        print(f"     • {project}: {metrics_count} показателей")
    
    return {
        "last_update": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "kpi": kpi_data,
        "projects": projects_data
    }

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========

def check_auth():
    """Проверка авторизации"""
    return 'user' in session

# ========== МАРШРУТЫ ==========

@app.route('/')
def dashboard():
    """Главная страница"""
    data = load_data()
    
    # Обработка KPI для отображения
    common_kpi_raw = data.get('kpi', {})
    processed_common_kpi = []
    
    if isinstance(common_kpi_raw, dict):
        for section_name, metrics in common_kpi_raw.items():
            if isinstance(metrics, dict):
                # Разделяем total и остальные показатели
                total_value = metrics.get('total', 0)
                other_items = []
                
                for metric_name, metric_value in metrics.items():
                    if metric_name != 'total':
                        other_items.append({'key': metric_name, 'value': metric_value})
                
                processed_common_kpi.append({
                    'type': 'section',
                    'name': section_name,
                    'total': total_value,
                    'items': other_items
                })
    
    # Подготовка проектов для отображения
    projects_data = []
    for project_name, project_data in data.get('projects', {}).items():
        periods = project_data.get('periods', {})
        if periods:
            # Берем последний период
            latest_period = max(periods.keys()) if periods else '2026'
            period_data = periods.get(latest_period, {})
            summary = period_data.get('summary', {})
        else:
            summary = {}
        
        projects_data.append({
            'name': project_name,
            'summary': summary,
            'dashboard': project_data.get('dashboard', '#'),
            'total_metrics': len(summary),
            'tracked_metrics': project_data.get('tracked_metrics', [])
        })
    
    return render_template('dashboard.html',
                         common_kpi=processed_common_kpi,
                         projects=projects_data,
                         last_update=data.get('last_update', 'Нет данных'),
                         total_projects=len(projects_data))

@app.route('/10001000001100001110101000011111010001000000100001111101010')
def soon_page():
    """Страница в разработке"""
    return render_template('soon.html')

@app.route('/chat')
def chat_page():
    """Страница чата"""
    return render_template('chat.html')

@app.route('/api/chat', methods=['POST'])
def chat_with_ai():
    """API чата"""
    try:
        user_message = request.json.get('message', '').strip()
        
        if not user_message:
            return jsonify({'success': False, 'error': 'Сообщение не может быть пустым'})
        
        data = load_data()
        response = "📊 Текущие показатели:\n\n"
        
        # Добавляем KPI
        response += "🔹 KPI:\n"
        for section, metrics in data.get('kpi', {}).items():
            response += f"  {section}:\n"
            for name, value in metrics.items():
                response += f"    • {name}: {value}\n"
        
        # Добавляем проекты
        if data.get('projects'):
            response += "\n🔹 Проекты:\n"
            for project_name, project_data in data.get('projects', {}).items():
                summary = project_data.get('periods', {}).get('2026', {}).get('summary', {})
                if summary:
                    response += f"  {project_name}:\n"
                    for name, value in summary.items():
                        response += f"    • {name}: {value}\n"
        
        return jsonify({'success': True, 'response': response})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/data')
def api_data():
    """API для получения данных"""
    data = load_data()
    return jsonify(data)

@app.route('/static/<path:filename>')
def static_files(filename):
    return send_from_directory(app.static_folder, filename)

@app.route('/admin')
def admin_panel():
    """Админ панель"""
    if not check_auth():
        return redirect('/login')
    data = load_data()
    return render_template('admin.html', data=data, last_update=data.get('last_update', 'Нет данных'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Страница входа"""
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == 'admin' and password == 'admin':
            session['user'] = username
            return redirect('/admin')
        else:
            return '<script>alert("Неверный логин или пароль"); window.location.href="/login";</script>'
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)