from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, BooleanField, SelectField
from wtforms.validators import DataRequired, Length, Email, EqualTo, ValidationError, Optional
from app.models import User

class RegistrationForm(FlaskForm):
    username = StringField('Kullanıcı Adı', 
                           validators=[DataRequired(), Length(min=2, max=20)])
    email = StringField('E-posta',
                        validators=[DataRequired(), Email()])
    password = PasswordField('Şifre', validators=[DataRequired()])
    confirm_password = PasswordField('Şifreyi Doğrula',
                                     validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Kayıt Ol')

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data).first()
        if user:
            raise ValidationError('Bu kullanıcı adı zaten alınmış. Lütfen farklı bir kullanıcı adı seçin.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data).first()
        if user:
            raise ValidationError('Bu e-posta adresi zaten kullanımda. Lütfen farklı bir e-posta adresi seçin.')

class LoginForm(FlaskForm):
    email = StringField('E-posta',
                        validators=[DataRequired(), Email()])
    password = PasswordField('Şifre', validators=[DataRequired()])
    remember = BooleanField('Beni Hatırla')
    submit = SubmitField('Giriş Yap')

class SettingsForm(FlaskForm):
    trendyol_api_key = StringField('Trendyol API Key', validators=[DataRequired()])
    trendyol_api_secret = StringField('Trendyol API Secret', validators=[DataRequired()])
    trendyol_supplier_id = StringField('Trendyol Supplier ID', validators=[DataRequired()])
    submit = SubmitField('Ayarları Kaydet') 