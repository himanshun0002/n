from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime
from sqlalchemy import event
from sqlalchemy.engine import Engine
from functools import wraps
import os
from gtts import gTTS
import tempfile
import base64
import uuid
from flask import send_file


app = Flask(__name__)
app.secret_key = "neeshu_secret_key_2024"

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_size': 10,
    'pool_recycle': 3600,
    'pool_pre_ping': True,
}

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access the translator."

# Admin required decorator
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash("Admin access required!")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function

# Enable WAL mode for SQLite (Admin only controls this)
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    # Only set basic pragmas for all connections
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()

# USER TABLE with Admin role
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), nullable=False)
    password = db.Column(db.String(150), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    translations = db.relationship('Translation', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    untranslated_words = db.relationship('UntranslatedWord', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    history = db.relationship('SearchHistory', backref='user', lazy='dynamic', cascade='all, delete-orphan')

# SEARCH HISTORY TABLE
class SearchHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    english_word = db.Column(db.String(200), nullable=False)
    translated_word = db.Column(db.String(500))
    target_language = db.Column(db.String(50), default='Spanish')
    status = db.Column(db.String(50), default='found')  # found, not_found, pending
    searched_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        db.Index('idx_history_user_date', 'user_id', 'searched_at'),
        db.Index('idx_history_word', 'english_word'),
    )

# TRANSLATION TABLE
class Translation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    english_word = db.Column(db.String(200), nullable=False)
    translated_word = db.Column(db.String(500), nullable=False)
    target_language = db.Column(db.String(50), default='Spanish')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    times_searched = db.Column(db.Integer, default=1)
    
    __table_args__ = (
        db.UniqueConstraint('english_word', 'target_language', 'user_id', name='unique_translation'),
        db.Index('idx_english_word', 'english_word'),
        db.Index('idx_target_language', 'target_language'),
        db.Index('idx_times_searched', 'times_searched'),
    )

# UNTRANSLATED WORDS TABLE
class UntranslatedWord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    english_word = db.Column(db.String(200), nullable=False)
    target_language = db.Column(db.String(50), default='Spanish')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(50), default='pending')
    
    __table_args__ = (
        db.UniqueConstraint('english_word', 'target_language', 'user_id', name='unique_untranslated'),
        db.Index('idx_untranslated_status', 'status'),
    )

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Initialize database with sample data
def init_db_with_sample_data():
    # Check if we have any users
    if User.query.count() == 0:
        print("Creating admin and sample users...")
        
        # Create admin user
        admin_user = User(
            username="admin",
            email="admin@neeshu.ai",
            password="admin123",
            is_admin=True
        )
        db.session.add(admin_user)
        
        # Create regular user
        regular_user = User(
            username="neeshu",
            email="neeshu@example.com",
            password="12",
            is_admin=False
        )
        db.session.add(regular_user)
        db.session.commit()
        
        # Add translations for regular user
        translations = [
            Translation(english_word="hello", translated_word="hola", target_language="Spanish", user_id=regular_user.id, times_searched=5),
            Translation(english_word="good morning", translated_word="buenos días", target_language="Spanish", user_id=regular_user.id, times_searched=3),
            Translation(english_word="thank you", translated_word="gracias", target_language="Spanish", user_id=regular_user.id, times_searched=7),
            Translation(english_word="goodbye", translated_word="adiós", target_language="Spanish", user_id=regular_user.id, times_searched=2),
            Translation(english_word="hello", translated_word="bonjour", target_language="French", user_id=regular_user.id, times_searched=4),
            Translation(english_word="please", translated_word="s'il vous plaît", target_language="French", user_id=regular_user.id, times_searched=3),
        ]
        
        for t in translations:
            db.session.add(t)
        
        # Add untranslated words
        untranslated = [
            UntranslatedWord(english_word="awesome", target_language="Spanish", user_id=regular_user.id),
            UntranslatedWord(english_word="beautiful", target_language="French", user_id=regular_user.id),
        ]
        
        for u in untranslated:
            db.session.add(u)
        
        # Add search history
        history = [
            SearchHistory(user_id=regular_user.id, english_word="hello", translated_word="hola", status="found"),
            SearchHistory(user_id=regular_user.id, english_word="goodbye", translated_word="adiós", status="found"),
            SearchHistory(user_id=regular_user.id, english_word="awesome", status="pending"),
            SearchHistory(user_id=regular_user.id, english_word="computer", status="not_found"),
        ]
        
        for h in history:
            db.session.add(h)
        
        db.session.commit()
        
        print("✅ Admin user created: admin / admin123")
        print("✅ Regular user created: neeshu / 12")
        print(f"✅ Added {len(translations)} translations")
        print(f"✅ Added {len(untranslated)} untranslated words")
        print(f"✅ Added {len(history)} history entries")

# Routes
@app.route("/")
def home():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        email = request.form.get("email")
        password = request.form.get("password")
        
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash("Username already exists!")
            return redirect(url_for("register"))
        
        user = User(username=username, email=email, password=password, is_admin=False)
        db.session.add(user)
        db.session.commit()
        
        flash("Registration successful! Please log in.")
        return redirect(url_for("login"))
    
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        
        user = User.query.filter_by(username=username, password=password).first()
        
        if user:
            login_user(user)
            flash(f"Welcome back, {username}!")
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid username or password!")
    
    return render_template("login.html")

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", name=current_user.username)

@app.route("/dictionary")
@login_required
def dictionary():
    return render_template("dictionary.html", name=current_user.username)

@app.route("/history")
@login_required
def history():
    return render_template("history.html", name=current_user.username)

# USER HISTORY API
@app.route("/api/history")
@login_required
def get_history():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    filter_type = request.args.get('filter', 'all')  # all, found, pending, not_found
    
    query = SearchHistory.query.filter_by(user_id=current_user.id)
    
    if filter_type != 'all':
        query = query.filter_by(status=filter_type)
    
    history = query.order_by(SearchHistory.searched_at.desc()).paginate(page=page, per_page=per_page)
    
    return jsonify({
        'items': [{
            'id': h.id,
            'word': h.english_word,
            'translation': h.translated_word,
            'language': h.target_language,
            'status': h.status,
            'searched_at': h.searched_at.strftime('%Y-%m-%d %H:%M:%S')
        } for h in history.items],
        'total': history.total,
        'pages': history.pages,
        'current_page': history.page
    })

@app.route("/api/history/clear", methods=["POST"])
@login_required
def clear_history():
    try:
        SearchHistory.query.filter_by(user_id=current_user.id).delete()
        db.session.commit()
        return jsonify({'success': True, 'message': 'History cleared'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route("/api/history/<int:history_id>", methods=["DELETE"])
@login_required
def delete_history_item(history_id):
    item = SearchHistory.query.filter_by(id=history_id, user_id=current_user.id).first()
    if item:
        db.session.delete(item)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Item not found'}), 404

# SEARCH WORD API (with history tracking)
@app.route("/api/search_word", methods=["POST"])
@login_required
def search_word():
    data = request.json
    english_word = data.get('word', '').strip().lower()
    target_lang = data.get('language', 'Spanish')
    
    if not english_word:
        return jsonify({'error': 'No word provided'}), 400
    
    # Search in translations table
    translation = Translation.query.filter_by(
        english_word=english_word,
        target_language=target_lang,
        user_id=current_user.id
    ).first()
    
    # Create history entry
    history_entry = SearchHistory(
        user_id=current_user.id,
        english_word=english_word,
        target_language=target_lang
    )
    
    if translation:
        # Update search count
        translation.times_searched += 1
        translation.updated_at = datetime.utcnow()
        
        # Update history
        history_entry.translated_word = translation.translated_word
        history_entry.status = 'found'
        
        db.session.commit()
        
        response = {
            'found': True,
            'translation': translation.translated_word,
            'times_searched': translation.times_searched,
            'created_at': translation.created_at.strftime('%Y-%m-%d'),
            'updated_at': translation.updated_at.strftime('%Y-%m-%d %H:%M')
        }
    else:
        # Check if in untranslated
        untranslated = UntranslatedWord.query.filter_by(
            english_word=english_word,
            target_language=target_lang,
            user_id=current_user.id
        ).first()
        
        if not untranslated:
            # Add to untranslated
            new_untranslated = UntranslatedWord(
                english_word=english_word,
                target_language=target_lang,
                user_id=current_user.id
            )
            db.session.add(new_untranslated)
            history_entry.status = 'pending'
            message = 'Word added to translation queue'
            in_queue = True
        else:
            history_entry.status = untranslated.status
            message = 'Word already in translation queue'
            in_queue = True
        
        response = {
            'found': False,
            'message': message,
            'in_queue': in_queue
        }
    
    db.session.add(history_entry)
    db.session.commit()
    
    return jsonify(response)

# ADD TRANSLATION API
@app.route("/api/add_translation", methods=["POST"])
@login_required
def add_translation():
    data = request.json
    english_word = data.get('english_word', '').strip().lower()
    translated_word = data.get('translated_word', '').strip()
    target_lang = data.get('language', 'Spanish')
    
    if not english_word or not translated_word:
        return jsonify({'error': 'Missing required fields'}), 400
    
    try:
        # Check if translation exists
        existing = Translation.query.filter_by(
            english_word=english_word,
            target_language=target_lang,
            user_id=current_user.id
        ).first()
        
        if existing:
            existing.translated_word = translated_word
            existing.times_searched += 1
            existing.updated_at = datetime.utcnow()
            message = 'Translation updated'
        else:
            new_translation = Translation(
                english_word=english_word,
                translated_word=translated_word,
                target_language=target_lang,
                user_id=current_user.id
            )
            db.session.add(new_translation)
            message = 'Translation added'
        
        # Remove from untranslated
        untranslated = UntranslatedWord.query.filter_by(
            english_word=english_word,
            target_language=target_lang,
            user_id=current_user.id
        ).first()
        
        if untranslated:
            db.session.delete(untranslated)
        
        # Update history entries for this word
        history_entries = SearchHistory.query.filter_by(
            user_id=current_user.id,
            english_word=english_word,
            target_language=target_lang,
            status='pending'
        ).all()
        
        for entry in history_entries:
            entry.status = 'found'
            entry.translated_word = translated_word
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': message})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

# USER APIs
@app.route("/api/untranslated_words")
@login_required
def get_untranslated_words():
    words = UntranslatedWord.query.filter_by(
        user_id=current_user.id
    ).order_by(UntranslatedWord.created_at.desc()).all()
    
    return jsonify([{
        'id': w.id,
        'word': w.english_word,
        'language': w.target_language,
        'status': w.status,
        'created_at': w.created_at.strftime('%Y-%m-%d %H:%M')
    } for w in words])

@app.route("/api/recent_translations")
@login_required
def get_recent_translations():
    translations = Translation.query.filter_by(
        user_id=current_user.id
    ).order_by(Translation.times_searched.desc()).limit(20).all()
    
    return jsonify([{
        'id': t.id,
        'english': t.english_word,
        'translated': t.translated_word,
        'language': t.target_language,
        'searches': t.times_searched,
        'updated_at': t.updated_at.strftime('%Y-%m-%d')
    } for t in translations])

# ADMIN ONLY ROUTES
@app.route("/admin")
@login_required
@admin_required
def admin_panel():
    return render_template("admin.html", name=current_user.username)

@app.route("/admin/wal_status")
@login_required
@admin_required
def admin_wal_status():
    from sqlalchemy import text
    
    try:
        # Enable WAL mode (admin only)
        db.session.execute(text("PRAGMA journal_mode=WAL"))
        db.session.execute(text("PRAGMA wal_autocheckpoint=1000"))
        db.session.execute(text("PRAGMA cache_size=2000"))
        db.session.execute(text("PRAGMA temp_store=MEMORY"))
        db.session.execute(text("PRAGMA mmap_size=30000000000"))
        db.session.commit()
        
        # Get current status
        journal_mode = db.session.execute(text("PRAGMA journal_mode")).fetchone()[0]
        wal_checkpoint = db.session.execute(text("PRAGMA wal_checkpoint")).fetchone()
        cache_size = db.session.execute(text("PRAGMA cache_size")).fetchone()[0]
        
        return jsonify({
            'journal_mode': journal_mode,
            'wal_checkpoint': str(wal_checkpoint),
            'cache_size': cache_size,
            'status': 'WAL mode enabled'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route("/admin/db_stats")
@login_required
@admin_required
def admin_db_stats():
    # Global stats for admin
    total_users = User.query.count()
    total_translations = Translation.query.count()
    total_untranslated = UntranslatedWord.query.count()
    total_history = SearchHistory.query.count()
    
    # Get database size
    db_path = 'instance/database.db'
    db_size = os.path.getsize(db_path) if os.path.exists(db_path) else 0
    
    return jsonify({
        'total_users': total_users,
        'total_translations': total_translations,
        'total_untranslated': total_untranslated,
        'total_history': total_history,
        'db_size_mb': round(db_size / (1024 * 1024), 2),
        'timestamp': datetime.utcnow().isoformat()
    })

@app.route("/admin/users")
@login_required
@admin_required
def admin_users():
    users = User.query.all()
    return jsonify([{
        'id': u.id,
        'username': u.username,
        'email': u.email,
        'is_admin': u.is_admin,
        'created_at': u.created_at.strftime('%Y-%m-%d'),
        'translations_count': u.translations.count(),
        'history_count': u.history.count()
    } for u in users])

@app.route("/admin/vacuum", methods=["POST"])
@login_required
@admin_required
def admin_vacuum():
    try:
        from sqlalchemy import text
        db.session.execute(text("VACUUM"))
        db.session.commit()
        return jsonify({'success': True, 'message': 'Database vacuum completed'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# USER STATS API
@app.route("/api/user_stats")
@login_required
def user_stats():
    return jsonify({
        'translations': current_user.translations.count(),
        'pending': current_user.untranslated_words.count(),
        'history': current_user.history.count(),
        'most_searched': current_user.translations.order_by(Translation.times_searched.desc()).first().english_word if current_user.translations.first() else None
    })
# Add this with your other routes
@app.route("/tts")
@login_required
def text_to_speech():
    return render_template("tts.html", name=current_user.username)

# gTTS API Route - Convert text to speech and return audio
@app.route("/api/tts", methods=["POST"])
@login_required
def generate_speech():
    data = request.json
    text = data.get('text', '').strip()
    lang = data.get('lang', 'en')
    
    if not text:
        return jsonify({'error': 'No text provided'}), 400
    
    try:
        # Create a temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
        temp_path = temp_file.name
        temp_file.close()
        
        # Map UI language codes to gTTS compatible codes
        lang_map = {
            'en-US': 'en',
            'en-GB': 'en',
            'es-ES': 'es',
            'fr-FR': 'fr',
            'de-DE': 'de',
            'it-IT': 'it',
            'pt-PT': 'pt',
            'ru-RU': 'ru',
            'ja-JP': 'ja',
            'ko-KR': 'ko',
            'zh-CN': 'zh-CN',
            'hi-IN': 'hi',
            'ar-SA': 'ar',
            'ur-PK': 'ur',
            'fa-IR': 'fa',
            'tr-TR': 'tr',
            'nl-NL': 'nl',
            'pl-PL': 'pl',
            'th-TH': 'th',
            'vi-VN': 'vi',
            'id-ID': 'id',
            'ms-MY': 'ms',
            'ta-IN': 'ta',
            'te-IN': 'te',
            'kn-IN': 'kn',
            'ml-IN': 'ml',
            'bn-IN': 'bn',
            'gu-IN': 'gu',
            'mr-IN': 'mr',
            'pa-IN': 'pa',
            'ur': 'ur'
        }
        
        gtts_lang = lang_map.get(lang, 'en')
        
        # Generate speech with gTTS
        tts = gTTS(text=text, lang=gtts_lang)
        tts.save(temp_path)
        
        # Read the audio file and encode to base64
        with open(temp_path, 'rb') as audio_file:
            audio_data = base64.b64encode(audio_file.read()).decode('utf-8')
        
        # Clean up temp file
        os.unlink(temp_path)
        
        return jsonify({
            'success': True,
            'audio': audio_data,
            'format': 'mp3'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Download MP3 file
@app.route("/api/tts/download", methods=["POST"])
@login_required
def download_speech():
    data = request.json
    text = data.get('text', '').strip()
    lang = data.get('lang', 'en')
    
    if not text:
        return jsonify({'error': 'No text provided'}), 400
    
    try:
        # Map language code
        lang_map = {
            'en-US': 'en', 'en-GB': 'en', 'es-ES': 'es', 'fr-FR': 'fr',
            'de-DE': 'de', 'it-IT': 'it', 'pt-PT': 'pt', 'ru-RU': 'ru',
            'ja-JP': 'ja', 'ko-KR': 'ko', 'zh-CN': 'zh-CN', 'hi-IN': 'hi',
            'ar-SA': 'ar', 'ur-PK': 'ur', 'fa-IR': 'fa', 'ur': 'ur'
        }
        
        gtts_lang = lang_map.get(lang, 'en')
        
        # Generate unique filename
        filename = f"tts_{uuid.uuid4().hex}.mp3"
        filepath = os.path.join(tempfile.gettempdir(), filename)
        
        # Generate speech
        tts = gTTS(text=text, lang=gtts_lang)
        tts.save(filepath)
        
        # Send file
        return send_file(
            filepath,
            as_attachment=True,
            download_name=f"speech_{gtts_lang}_{uuid.uuid4().hex[:8]}.mp3",
            mimetype="audio/mpeg"
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500
# LOGOUT
@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.")
    return redirect(url_for("home"))

if __name__ == "__main__":
    with app.app_context():
        # Drop all tables and recreate
        db.drop_all()
        db.create_all()
        
        # Initialize with sample data
        init_db_with_sample_data()
        
        print("\n" + "="*50)
        print("✅ Database initialized successfully!")
        print("="*50)
        print("👤 Admin user: admin / admin123")
        print("👤 Regular user: neeshu / 12")
        print("="*50 + "\n")
    
    app.run(debug=True)