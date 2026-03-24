from flask import Blueprint
from datetime import datetime
import pytz

main = Blueprint('main', __name__)

@main.app_template_filter('timestamp_to_datetime_str')
def timestamp_to_datetime_str(timestamp):
    """Converts a Unix timestamp to a formatted datetime string in 'Europe/Istanbul' timezone."""
    try:
        dt_object = datetime.fromtimestamp(int(timestamp), tz=pytz.timezone('Europe/Istanbul'))
        return dt_object.strftime('%d.%m.%Y %H:%M')
    except (ValueError, TypeError):
        return "Geçersiz Tarih"

from . import routes 