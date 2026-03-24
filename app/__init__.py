from flask import Flask
from config import Config
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import LoginManager
from flask_migrate import Migrate

db = SQLAlchemy()
bcrypt = Bcrypt()
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message_category = 'info'
migrate = Migrate()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)

    # Para birimi formatı için özel Jinja2 filtresi
    @app.template_filter('format_currency')
    def format_currency(value):
        """Sayıları 1.234,56 formatında gösterir."""
        if value is None:
            return "0,00"
        try:
            # Önce sayıyı standart bir formata getir (ör: 1234.56)
            val = float(value)
            # format(val, ',.2f') -> 1,234.56 (İngilizce formatı)
            # Sonra ayraçları değiştiriyoruz.
            return f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except (ValueError, TypeError):
            return value

    # Tarih formatı için özel Jinja2 filtresi
    @app.template_filter('format_date')
    def format_date(value):
        """Tarihi '25 Haziran 2024' formatında gösterir."""
        from datetime import datetime
        import locale
        
        # Türkçe ay isimleri için locale ayarı
        try:
            locale.setlocale(locale.LC_TIME, 'tr_TR.UTF-8')
        except locale.Error:
            # Sistemde tr_TR.UTF-8 yüklü değilse, standart bir formata dön
            locale.setlocale(locale.LC_TIME, '')

        if value == "now":
            dt = datetime.now()
            return dt.strftime('%d %B %Y')
        return value

    # Blueprint'leri kaydetme
    from app.auth.routes import auth as auth_blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')

    from app.main.routes import main as main_blueprint
    app.register_blueprint(main_blueprint)

    return app 