from .base import *

DEBUG = True

# Local-only fallback so development works without .env. Never used in production.
if not SECRET_KEY:
    SECRET_KEY = "django-insecure-local-development-only-not-for-production"

ALLOWED_HOSTS = ['127.0.0.1', 'localhost']

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'TaxBuddyApp' / 'static']