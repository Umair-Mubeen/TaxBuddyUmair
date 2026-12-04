from .base import *

from django.core.exceptions import ImproperlyConfigured


def _required(name):
    value = os.getenv(name, "")
    if not value:
        raise ImproperlyConfigured(f"{name} is missing from TaxBuddy/TaxBuddy/.env")
    return value


SECRET_KEY = _required("DJANGO_SECRET_KEY")

DEBUG = False
# Static files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'


STATICFILES_DIRS = [
    BASE_DIR / 'TaxBuddyApp' / 'static',
]
# Media files (uploads)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

ALLOWED_HOSTS = ['taxbuddyumair.com', 'www.taxbuddyumair.com', '.taxbuddyumair.com', '31.97.49.72']
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv("DB_NAME", "taxbuddyumair"),
        'USER': os.getenv("DB_USER", "taxbuddyuser"),
        'PASSWORD': _required("DB_PASSWORD"),
        'HOST': os.getenv("DB_HOST", "localhost"),
        'PORT': os.getenv("DB_PORT", "3306"),
    }
}
ROOT_URLCONF = 'TaxBuddy.urls'
WSGI_APPLICATION = 'TaxBuddy.wsgi.application'

# Cookies only over HTTPS (the site is HTTPS-only behind Nginx).
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True