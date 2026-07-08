import os
import csv
import io
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# ---------- App Initialization ----------
app = Flask(__name__)
app.config['SECRET_KEY'] = 'neovital-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///neovital.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------- Database Models ----------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'nurse', 'doctor', 'admin'
    full_name = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Patient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(10))
    age_group = db.Column(db.String(30))  # auto-calculated
    admission_date = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))

    vitals = db.relationship('VitalSigns', backref='patient', lazy=True, cascade='all, delete-orphan')
    medications = db.relationship('Medication', backref='patient', lazy=True, cascade='all, delete-orphan')

class VitalSigns(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patient.id'), nullable=False)
    recorded_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    temperature = db.Column(db.Float)       # °C
    heart_rate = db.Column(db.Integer)      # bpm
    respiratory_rate = db.Column(db.Integer)# breaths/min
    oxygen_saturation = db.Column(db.Float) # %
    systolic_bp = db.Column(db.Integer)     # mmHg
    diastolic_bp = db.Column(db.Integer)    # mmHg
    weight = db.Column(db.Float)            # kg
    height = db.Column(db.Float)            # cm
    pews_score = db.Column(db.Integer)      # calculated
    notes = db.Column(db.Text)

class Medication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patient.id'), nullable=False)
    drug_name = db.Column(db.String(100), nullable=False)
    dose = db.Column(db.String(50))
    route = db.Column(db.String(50))
    frequency = db.Column(db.String(50))
    start_time = db.Column(db.DateTime, default=datetime.utcnow)
    administered_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    notes = db.Column(db.Text)

class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patient.id'))
    vital_id = db.Column(db.Integer, db.ForeignKey('vital_signs.id'))
    message = db.Column(db.String(300))
    severity = db.Column(db.String(20))     # 'info', 'warning', 'critical'
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    patient = db.relationship('Patient', backref='alerts')
    vital = db.relationship('VitalSigns', backref='alerts')

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    action = db.Column(db.String(200))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

# ---------- Helper: Determine Age Group ----------
def calculate_age_group(dob):
    today = datetime.utcnow().date()
    days = (today - dob).days
    if days <= 28:
        return "Neonate (0-28 days)"
    elif days <= 365:
        return "Infant (1-12 months)"
    elif days <= 3*365:
        return "Toddler (1-3 years)"
    elif days <= 5*365:
        return "Preschool (3-5 years)"
    elif days <= 12*365:
        return "School-age (6-12 years)"
    else:
        return "Adolescent (13-18 years)"

# ---------- Pediatric Reference Ranges (simplified) ----------
REFERENCE_RANGES = {
    "Neonate (0-28 days)": {
        "hr_low": 100, "hr_high": 180,
        "rr_low": 30, "rr_high": 60,
        "sbp_low": 50, "sbp_high": 75,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 90
    },
    "Infant (1-12 months)": {
        "hr_low": 100, "hr_high": 160,
        "rr_low": 25, "rr_high": 40,
        "sbp_low": 70, "sbp_high": 100,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 92
    },
    "Toddler (1-3 years)": {
        "hr_low": 90, "hr_high": 150,
        "rr_low": 20, "rr_high": 30,
        "sbp_low": 80, "sbp_high": 110,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 92
    },
    "Preschool (3-5 years)": {
        "hr_low": 80, "hr_high": 140,
        "rr_low": 20, "rr_high": 25,
        "sbp_low": 80, "sbp_high": 110,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 92
    },
    "School-age (6-12 years)": {
        "hr_low": 70, "hr_high": 120,
        "rr_low": 18, "rr_high": 25,
        "sbp_low": 90, "sbp_high": 120,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 94
    },
    "Adolescent (13-18 years)": {
        "hr_low": 60, "hr_high": 100,
        "rr_low": 12, "rr_high": 20,
        "sbp_low": 100, "sbp_high": 120,
        "temp_low": 36.5, "temp_high": 37.5,
        "spo2_low": 94
    }
}

# ---------- PEWS Calculation (simplified) ----------
def calculate_pews(age_group, hr, rr, sbp, spo2, temp):
    ranges = REFERENCE_RANGES.get(age_group)
    if not ranges:
        return 0, []
    score = 0
    alerts = []
    # Heart rate
    if hr < ranges['hr_low']:
        score += 1
        alerts.append(f"Bradycardia (HR {hr} < {ranges['hr_low']})")
    elif hr > ranges['hr_high']:
        score += 1
        alerts.append(f"Tachycardia (HR {hr} > {ranges['hr_high']})")
    # Respiratory rate
    if rr < ranges['rr_low']:
        score += 1
        alerts.append(f"Bradypnea (RR {rr} < {ranges['rr_low']})")
    elif rr > ranges['rr_high']:
        score += 1
        alerts.append(f"Tachypnea (RR {rr} > {ranges['rr_high']})")
    # Systolic BP
    if sbp < ranges['sbp_low']:
        score += 2
        alerts.append(f"Hypotension (SBP {sbp} < {ranges['sbp_low']})")
    # SpO2
    if spo2 < ranges['spo2_low']:
        score += 3
        alerts.append(f"Hypoxia (SpO2 {spo2}% < {ranges['spo2_low']}%)")
    # Temperature
    if temp < ranges['temp_low']:
        score += 1
        alerts.append(f"Hypothermia (Temp {temp}°C < {ranges['temp_low']})")
    elif temp > ranges['temp_high']:
        score += 1
        alerts.append(f"Hyperthermia (Temp {temp}°C > {ranges['temp_high']})")
    return score, alerts

# ---------- Role-Based Access Decorators ----------
def role_required(roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if current_user.role not in roles:
                flash('You do not have permission to access this page.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ---------- Flask-Login User Loader ----------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ---------- Audit Log Helper ----------
def add_audit(action):
    audit = AuditLog(user_id=current_user.id, action=action)
    db.session.add(audit)
    db.session.commit()

# ---------- Routes ----------

@app.route('/')
def index():
    return redirect(url_for('dashboard'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash(f'Welcome, {user.full_name}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    search = request.args.get('search', '')
    if search:
        patients = Patient.query.filter(
            (Patient.first_name.ilike(f'%{search}%')) |
            (Patient.last_name.ilike(f'%{search}%'))
        ).order_by(Patient.admission_date.desc()).all()
    else:
        patients = Patient.query.order_by(Patient.admission_date.desc()).all()
    return render_template('dashboard.html', patients=patients, search=search)

@app.route('/patient/register', methods=['GET', 'POST'])
@login_required
@role_required(['nurse', 'admin'])
def register_patient():
    if request.method == 'POST':
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        dob = datetime.strptime(request.form['dob'], '%Y-%m-%d').date()
        gender = request.form['gender']
        patient = Patient(first_name=first_name, last_name=last_name,
                          date_of_birth=dob, gender=gender,
                          age_group=calculate_age_group(dob),
                          created_by=current_user.id)
        db.session.add(patient)
        db.session.commit()
        add_audit(f"Registered patient {first_name} {last_name}")
        flash('Patient registered successfully!', 'success')
        return redirect(url_for('dashboard'))
    return render_template('register_patient.html')

@app.route('/patient/<int:patient_id>')
@login_required
def patient_detail(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    vitals = VitalSigns.query.filter_by(patient_id=patient_id).order_by(VitalSigns.timestamp.desc()).all()
    # Data for charts (last 20 records)
    chart_vitals = VitalSigns.query.filter_by(patient_id=patient_id).order_by(VitalSigns.timestamp.asc()).limit(20).all()
    return render_template('patient_detail.html', patient=patient, vitals=vitals, chart_vitals=chart_vitals)

@app.route('/patient/<int:patient_id>/vitals', methods=['GET', 'POST'])
@login_required
@role_required(['nurse', 'doctor'])
def record_vitals(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    if request.method == 'POST':
        try:
            temp = float(request.form['temperature'])
            hr = int(request.form['heart_rate'])
            rr = int(request.form['respiratory_rate'])
            spo2 = float(request.form['oxygen_saturation'])
            sbp = int(request.form['systolic_bp'])
            dbp = int(request.form['diastolic_bp'])
            weight = float(request.form['weight']) if request.form['weight'] else None
            height = float(request.form['height']) if request.form['height'] else None
            notes = request.form.get('notes', '')

            # Calculate PEWS
            pews, alert_msgs = calculate_pews(patient.age_group, hr, rr, sbp, spo2, temp)

            vital = VitalSigns(
                patient_id=patient_id,
                recorded_by=current_user.id,
                temperature=temp,
                heart_rate=hr,
                respiratory_rate=rr,
                oxygen_saturation=spo2,
                systolic_bp=sbp,
                diastolic_bp=dbp,
                weight=weight,
                height=height,
                pews_score=pews,
                notes=notes
            )
            db.session.add(vital)
            db.session.commit()

            # Generate alerts for doctors if PEWS >=2 or any vital out of range
            if pews >= 2:
                severity = 'critical' if pews >= 4 else 'warning'
                msg = f"PEWS Score: {pews}. Alerts: {'; '.join(alert_msgs)}"
                alert = Alert(patient_id=patient_id, vital_id=vital.id, message=msg, severity=severity)
                db.session.add(alert)
                db.session.commit()

            add_audit(f"Recorded vitals for {patient.first_name} {patient.last_name}, PEWS={pews}")
            flash('Vital signs recorded successfully!', 'success')
            return redirect(url_for('patient_detail', patient_id=patient_id))
        except Exception as e:
            flash(f'Error recording vitals: {e}', 'danger')
            return redirect(request.url)
    return render_template('record_vitals.html', patient=patient)

@app.route('/patient/<int:patient_id>/medications', methods=['GET', 'POST'])
@login_required
@role_required(['nurse', 'doctor'])
def medications(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    if request.method == 'POST':
        med = Medication(
            patient_id=patient_id,
            drug_name=request.form['drug_name'],
            dose=request.form['dose'],
            route=request.form['route'],
            frequency=request.form['frequency'],
            administered_by=current_user.id,
            notes=request.form.get('notes', '')
        )
        db.session.add(med)
        db.session.commit()
        add_audit(f"Administered {med.drug_name} to {patient.first_name} {patient.last_name}")
        flash('Medication recorded!', 'success')
        return redirect(url_for('medications', patient_id=patient_id))
    meds = Medication.query.filter_by(patient_id=patient_id).order_by(Medication.start_time.desc()).all()
    return render_template('medications.html', patient=patient, medications=meds)

@app.route('/patient/<int:patient_id>/discharge')
@login_required
@role_required(['doctor', 'admin'])
def discharge_summary(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    vitals = VitalSigns.query.filter_by(patient_id=patient_id).order_by(VitalSigns.timestamp.desc()).limit(5).all()
    meds = Medication.query.filter_by(patient_id=patient_id).order_by(Medication.start_time.desc()).all()
    return render_template('discharge_summary.html', patient=patient, vitals=vitals, meds=meds)

@app.route('/alerts')
@login_required
def view_alerts():
    if current_user.role == 'nurse':
        flash('Only doctors and admins can view the alert inbox.', 'warning')
        return redirect(url_for('dashboard'))
    alerts = Alert.query.order_by(Alert.created_at.desc()).all()
    return render_template('alerts.html', alerts=alerts)

@app.route('/alerts/<int:alert_id>/read')
@login_required
def mark_alert_read(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.is_read = True
    db.session.commit()
    return redirect(url_for('view_alerts'))

@app.route('/export/csv/<int:patient_id>')
@login_required
def export_csv(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    vitals = VitalSigns.query.filter_by(patient_id=patient_id).order_by(VitalSigns.timestamp.asc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Timestamp', 'Temperature', 'Heart Rate', 'Respiratory Rate', 'SpO2', 'SBP', 'DBP', 'Weight', 'Height', 'PEWS'])
    for v in vitals:
        writer.writerow([v.timestamp, v.temperature, v.heart_rate, v.respiratory_rate,
                         v.oxygen_saturation, v.systolic_bp, v.diastolic_bp, v.weight, v.height, v.pews_score])
    output.seek(0)
    return Response(output, mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment;filename={patient.first_name}_{patient.last_name}_vitals.csv"})

@app.route('/admin')
@login_required
@role_required(['admin'])
def admin_panel():
    users = User.query.all()
    return render_template('admin.html', users=users)

@app.route('/admin/user/add', methods=['POST'])
@login_required
@role_required(['admin'])
def add_user():
    username = request.form['username']
    password = request.form['password']
    role = request.form['role']
    full_name = request.form['full_name']
    if User.query.filter_by(username=username).first():
        flash('Username already exists.', 'danger')
    else:
        user = User(username=username,
                    password_hash=generate_password_hash(password),
                    role=role, full_name=full_name)
        db.session.add(user)
        db.session.commit()
        add_audit(f"Added user {username}")
        flash('User created.', 'success')
    return redirect(url_for('admin_panel'))

@app.route('/audit_log')
@login_required
@role_required(['admin'])
def audit_log():
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    return render_template('audit_log.html', logs=logs)

# ---------- Create database and default users ----------
@app.before_request
def create_tables():
    db.create_all()
    # Seed default users if none exist
    if User.query.count() == 0:
        admin = User(username='admin', password_hash=generate_password_hash('admin123'),
                     role='admin', full_name='System Admin')
        nurse = User(username='nurse', password_hash=generate_password_hash('nurse123'),
                     role='nurse', full_name='Nurse Jane')
        doctor = User(username='doctor', password_hash=generate_password_hash('doctor123'),
                      role='doctor', full_name='Dr. Smith')
        db.session.add_all([admin, nurse, doctor])
        db.session.commit()

# ---------- Context processor to inject unread alerts count ----------
@app.context_processor
def inject_unread_alerts():
    if current_user.is_authenticated and current_user.role in ['doctor', 'admin']:
        unread = Alert.query.filter_by(is_read=False).count()
    else:
        unread = 0
    return dict(unread_alerts=unread)

if __name__ == '__main__':
    app.run(debug=True, port=5000)