import os
import json
import secrets
from urllib.parse import urlparse
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, Response, stream_with_context
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from scanner.crawlrice import run as run_scanner

# --- App Configuration ---
app = Flask(__name__)
app.config['SECRET_KEY'] = secrets.token_hex(16)
REPORTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reports')
if not os.path.exists(REPORTS_DIR):
    os.makedirs(REPORTS_DIR)

# --- User Authentication Setup ---
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin):
    def __init__(self, id, username, password):
        self.id = id
        self.username = username
        self.password = password

# For demonstration, we use a hardcoded user. 
# In a real application, you would load users from a database.
users = {'1': User(id='1', username='admin', password='password')}

@login_manager.user_loader
def load_user(user_id):
    return users.get(user_id)

# --- Custom Jinja2 Filter ---
@app.template_filter('datetimeformat')
def datetimeformat(value, format='%d %B %Y %H:%M'):
    if value:
        try:
            # Parse ISO format and then format it
            dt_object = datetime.fromisoformat(value)
            return dt_object.strftime(format)
        except (ValueError, TypeError):
            return value
    return "N/A"

# --- Routes ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user_to_login = next((user for user in users.values() if user.username == username), None)
        
        if user_to_login and user_to_login.password == password:
            login_user(user_to_login)
            return redirect(url_for('index'))
        else:
            flash('Username atau password salah. Silakan coba lagi.')
            
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    report_files = [f for f in os.listdir(REPORTS_DIR) if f.endswith('.json')]
    reports_summary = []
    for filename in report_files:
        try:
            with open(os.path.join(REPORTS_DIR, filename), 'r', encoding='utf-8') as f:
                data = json.load(f)
                domain = urlparse(data.get('base_url', '')).netloc
                reports_summary.append({
                    'filename': filename,
                    'domain': domain or 'N/A',
                    'vuln_count': data.get('summary', {}).get('vulnerabilities_found', 0),
                    'scan_date': data.get('tested_at', '')
                })
        except (json.JSONDecodeError, KeyError) as e:
            print(f"Warning: Could not parse report {filename}: {e}")
            
    return render_template('index.html', reports=reports_summary)

@app.route('/report/<filename>')
@login_required
def view_report(filename):
    try:
        filepath = os.path.join(REPORTS_DIR, filename)
        with open(filepath, 'r', encoding='utf-8') as f:
            report_data = json.load(f)
        return render_template('report.html', report=report_data, filename=filename)
    except FileNotFoundError:
        return "Laporan tidak ditemukan.", 404
    except json.JSONDecodeError:
        return "Gagal memuat laporan, file JSON tidak valid.", 500

@app.route('/scan')
@login_required
def scan():
    return render_template('scan.html')

@app.route('/start_scan', methods=['POST'])
@login_required
def start_scan():
    # Store scan parameters in the session
    session['scan_params'] = {
        'url': request.form['url'],
        'attacker_user': request.form['attacker_user'],
        'attacker_pass': request.form['attacker_pass'],
        'victim_user': request.form['victim_user'],
        'victim_pass': request.form['victim_pass']
    }
    return render_template('scan_progress.html')

@app.route('/stream_scan_logs')
@login_required
def stream_scan_logs():
    def generate_logs():
        params = session.get('scan_params')
        if not params:
            yield "data: [ERROR] Parameter scan tidak ditemukan di sesi.\n\n"
            return

        try:
            # Using stream_with_context to ensure the generator runs within the app context
            scanner_generator = run_scanner(
                base_url=params['url'],
                attacker_user=params['attacker_user'],
                attacker_pass=params['attacker_pass'],
                victim_user=params['victim_user'],
                victim_pass=params['victim_pass']
            )
            for log_line in scanner_generator:
                yield f"data: {log_line}\n\n"
                
        except Exception as e:
            yield f"data: [FATAL ERROR] Terjadi kesalahan saat menjalankan scanner: {e}\n\n"
        finally:
            yield "data: ---SCAN-END---\n\n"

    return Response(stream_with_context(generate_logs()), mimetype='text/event-stream')

@app.route('/clear_reports', methods=['POST'])
@login_required
def clear_reports():
    for filename in os.listdir(REPORTS_DIR):
        file_path = os.path.join(REPORTS_DIR, filename)
        try:
            if os.path.isfile(file_path):
                os.unlink(file_path)
        except Exception as e:
            print(f"Gagal menghapus {file_path}. Alasan: {e}")
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)