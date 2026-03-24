from app import db, login_manager
from flask_login import UserMixin
from datetime import date
from werkzeug.security import generate_password_hash
from sqlalchemy import func, event

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class User(db.Model, UserMixin):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    
    # User-specific Trendyol API credentials
    trendyol_api_key = db.Column(db.String(255), nullable=True)
    trendyol_api_secret = db.Column(db.String(255), nullable=True)
    trendyol_supplier_id = db.Column(db.String(255), nullable=True)

    products = db.relationship('Product', backref='owner', lazy='dynamic', cascade="all, delete-orphan")
    expenses = db.relationship('Expense', backref='owner', lazy='dynamic', cascade="all, delete-orphan")

    def __repr__(self):
        return f'User({self.username}, {self.email})'

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

class Product(db.Model):
    __tablename__ = 'products'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # Yeni eklenen ürün bilgisi alanları
    name = db.Column(db.String(255), nullable=True)
    image_url = db.Column(db.String(2048), nullable=True)
    category_name = db.Column(db.String(255), nullable=True)
    model_code = db.Column(db.String(100), nullable=True, index=True)
    color = db.Column(db.String(50), nullable=True)
    size = db.Column(db.String(50), nullable=True)
    stock = db.Column(db.Integer, nullable=True)
    sale_price = db.Column(db.Float, nullable=True)
    
    # Mevcut ve güncellenen alanlar
    barcode = db.Column(db.String(100), nullable=True, index=True)
    commission_rate = db.Column(db.Numeric(10, 2), nullable=True)
    vat_rate = db.Column(db.Numeric(5, 2), nullable=True)
    desi = db.Column(db.Numeric(10, 2), nullable=True)
    
    # Yeni eklenen maliyet alanları
    cost = db.Column(db.Float, nullable=True)
    cost_vat_rate = db.Column(db.Float, nullable=True)
    
    # Kullanıcı ilişkisi
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    def __repr__(self):
        return f'<Product {self.id}: {self.name} - {self.barcode}>'

    def to_dict(self):
        return {
            'id': self.id,
            'barcode': self.barcode,
            'model_code': self.model_code,
            'name': self.name,
            'color': self.color,
            'size': self.size,
            'stock': self.stock,
            'sale_price': self.sale_price,
            'cost': self.cost,
            'cost_vat_rate': self.cost_vat_rate,
            'image_url': self.image_url,
            'category_name': self.category_name,
            'desi': self.desi
        }

# Event listener to set default values for existing columns on new records
# This helps if you have old code that doesn't set these new fields.
@event.listens_for(Product, 'before_insert')
def receive_before_insert(mapper, connection, target):
    if target.name is None:
        target.name = ''
    if target.image_url is None:
        target.image_url = ''
    if target.category_name is None:
        target.category_name = ''
    if target.model_code is None:
        target.model_code = ''

class Expense(db.Model):
    __tablename__ = 'expenses'
    
    id = db.Column(db.Integer, primary_key=True)
    expense_type = db.Column(db.String(100, collation='utf8mb4_general_ci'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    def __repr__(self):
        return f"<Expense {self.expense_type}: {self.amount}>"

class CargoPrice(db.Model):
    __tablename__ = 'cargo_prices'
    id = db.Column(db.Integer, primary_key=True)
    desi = db.Column(db.Integer, nullable=False)
    company_name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    created_at = db.Column(db.TIMESTAMP, server_default=db.func.current_timestamp())
    updated_at = db.Column(db.TIMESTAMP, server_default=db.func.current_timestamp(), onupdate=db.func.current_timestamp())

    __table_args__ = (db.UniqueConstraint('desi', 'company_name', name='desi_company_unique'),)

    def __repr__(self):
        return f"<CargoPrice {self.company_name} - {self.desi} Desi: {self.price}>"

class CargoCompanyMapping(db.Model):
    __tablename__ = 'cargo_company_mappings'
    id = db.Column(db.Integer, primary_key=True)
    tracking_code_prefix = db.Column(db.String(10), nullable=False, unique=True)
    company_name_in_db = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))

    def __repr__(self):
        return f"<CargoMapping {self.tracking_code_prefix} -> {self.company_name_in_db}>" 