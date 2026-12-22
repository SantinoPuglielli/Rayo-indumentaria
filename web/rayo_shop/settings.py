"""
Configuración de Django para Rayo Indumentaria.

Toda la configuración que cambia entre tu PC y el servidor se lee de
variables de entorno (o de un archivo `.env` en desarrollo). Mirá
`.env.example` para ver la lista completa.

- En desarrollo: sin configurar nada usa SQLite y DEBUG=True.
- En producción: definir DEBUG=False, SECRET_KEY, DATABASE_URL, etc.
"""

import os
import sys
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# El .env es opcional: en el host las variables se cargan desde su panel.
environ.Env.read_env(BASE_DIR / ".env")

# -----------------------------------------------------------
# Seguridad y modo debug
# -----------------------------------------------------------
DEBUG = env.bool("DEBUG", default=False)

SECRET_KEY = env("SECRET_KEY", default="")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-solo-para-desarrollo-local"
    else:
        raise ImproperlyConfigured("Falta la variable de entorno SECRET_KEY (obligatoria con DEBUG=False).")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# Render define esta variable automáticamente con el dominio del servicio.
RENDER_EXTERNAL_HOSTNAME = env("RENDER_EXTERNAL_HOSTNAME", default="")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")

# URL pública del sitio, sin "/" al final. Mercado Pago la usa para volver
# al sitio y para mandar las notificaciones (webhook).
SITE_URL = env("SITE_URL", default="").rstrip("/")
if not SITE_URL:
    SITE_URL = f"https://{RENDER_EXTERNAL_HOSTNAME}" if RENDER_EXTERNAL_HOSTNAME else "http://127.0.0.1:8000"

# -----------------------------------------------------------
# Aplicaciones instaladas
# -----------------------------------------------------------
INSTALLED_APPS = [
    "jazzmin",  # tiene que ir antes de django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    # Apps del proyecto
    "core",
    "apps.accounts",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
    "apps.panel",
    "apps.payments",
    "apps.reports",
    "apps.auditoria",
]

# -----------------------------------------------------------
# Middleware
# -----------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # sirve los archivos estáticos
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "rayo_shop.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.carousel_slides",
                "core.context_processors.layout_meta",
                "core.context_processors.tienda",
            ],
        },
    },
]

WSGI_APPLICATION = "rayo_shop.wsgi.application"

# -----------------------------------------------------------
# Base de datos
# -----------------------------------------------------------
# Se configura con una sola variable, DATABASE_URL. Ejemplos:
#   PostgreSQL: postgres://usuario:clave@host:5432/nombre_db
#   SQLite:     sqlite:///db.sqlite3   (por defecto si no se define nada)
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# -----------------------------------------------------------
# Contraseñas
# -----------------------------------------------------------
# En los tests se usa un hasheo rápido de contraseñas (sólo afecta a `manage.py test`).
if len(sys.argv) > 1 and sys.argv[1] == "test":
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_REDIRECT_URL = "/"

# -----------------------------------------------------------
# Localización
# -----------------------------------------------------------
LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True

# -----------------------------------------------------------
# Archivos estáticos (CSS, JS, imágenes del diseño) y media (subidos)
# -----------------------------------------------------------
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "core" / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Si se define CLOUDINARY_URL, las imágenes que se suben desde el admin se
# guardan en Cloudinary. Es necesario en hosts gratuitos (como Render), que
# borran los archivos subidos cada vez que el servicio se reinicia.
# Se toleran errores comunes al pegarla: espacios, comillas o el prefijo "CLOUDINARY_URL=".
CLOUDINARY_URL = env("CLOUDINARY_URL", default="").strip().strip("'\"").strip()
if CLOUDINARY_URL.upper().startswith("CLOUDINARY_URL="):
    CLOUDINARY_URL = CLOUDINARY_URL.split("=", 1)[1].strip().strip("'\"").strip()
if CLOUDINARY_URL and (
    not CLOUDINARY_URL.startswith("cloudinary://") or "<" in CLOUDINARY_URL or "*" in CLOUDINARY_URL
):
    raise ImproperlyConfigured(
        "La variable CLOUDINARY_URL está mal copiada. Tiene que tener la forma "
        "cloudinary://API_KEY:API_SECRET@nombre_de_la_cuenta (sin <, >, asteriscos ni espacios)."
    )
os.environ["CLOUDINARY_URL"] = CLOUDINARY_URL  # la librería de Cloudinary la lee de acá
if not CLOUDINARY_URL:
    os.environ.pop("CLOUDINARY_URL", None)
USE_CLOUDINARY = bool(CLOUDINARY_URL)

if USE_CLOUDINARY:
    INSTALLED_APPS += ["cloudinary_storage", "cloudinary"]
    CLOUDINARY_STORAGE = {"PREFIX": env("CLOUDINARY_PREFIX", default="rayo")}
    _media_backend = "cloudinary_storage.storage.MediaCloudinaryStorage"
else:
    _media_backend = "django.core.files.storage.FileSystemStorage"

STORAGES = {
    "default": {"BACKEND": _media_backend},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

# Sin Cloudinary, Django sirve /media/ directamente (válido para una demo).
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=not USE_CLOUDINARY)

# -----------------------------------------------------------
# Seguridad en producción (HTTPS)
# -----------------------------------------------------------
if not DEBUG:
    # El host termina el HTTPS en su proxy y le avisa a Django con este header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 30)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    # Mercado Pago necesita poder abrir su checkout desde nuestro sitio.
    SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin-allow-popups"

# -----------------------------------------------------------
# Logs (en el host se ven en la consola / panel de logs)
# -----------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "[{levelname}] {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO"), "propagate": False},
    },
}

# -----------------------------------------------------------
# Mercado Pago
# -----------------------------------------------------------
# Access Token: de prueba (cuenta vendedora de prueba) o de producción.
# Se obtiene en https://www.mercadopago.com.ar/developers/panel
MERCADOPAGO_ACCESS_TOKEN = env("MP_ACCESS_TOKEN", default="")
# Clave secreta de las notificaciones (Webhooks) para validar la firma.
MERCADOPAGO_WEBHOOK_SECRET = env("MP_WEBHOOK_SECRET", default="")
# Texto que aparece en el resumen de tarjeta del comprador.
MERCADOPAGO_STATEMENT_DESCRIPTOR = env("MP_STATEMENT_DESCRIPTOR", default="RAYO INDUMENTARIA")

# -----------------------------------------------------------
# Aviso de cada venta al vendedor (ver apps/orders/avisos.py)
# -----------------------------------------------------------
RESEND_API_KEY = env("RESEND_API_KEY", default="").strip()
AVISO_VENTAS_EMAIL = env("AVISO_VENTAS_EMAIL", default="").strip()
AVISO_EMAIL_REMITENTE = env("AVISO_EMAIL_REMITENTE", default="Rayo Indumentaria <onboarding@resend.dev>")
AVISO_WHATSAPP_TELEFONO = env("AVISO_WHATSAPP_TELEFONO", default="").replace(" ", "").strip()
AVISO_WHATSAPP_APIKEY = env("AVISO_WHATSAPP_APIKEY", default="").strip()

# -----------------------------------------------------------
# Transferencia bancaria (datos que se muestran al cliente)
# -----------------------------------------------------------
TRANSFERENCIA = {
    "cbu": env("TRANSFER_CBU", default="0000003100033491289794"),
    "alias": env("TRANSFER_ALIAS", default="RAYO.INDUMENTARIA"),
    "titular": env("TRANSFER_TITULAR", default="RAYO INDUMENTARIA SRL"),
    "contacto": env("TRANSFER_CONTACTO", default=""),
}

# Descuento (en %) para quien paga por transferencia. 0 = sin descuento.
DESCUENTO_TRANSFERENCIA = env.int("DESCUENTO_TRANSFERENCIA", default=0)

# -----------------------------------------------------------
# Datos de la tienda (pie de página, "Sobre nosotros", contacto)
# -----------------------------------------------------------
TIENDA = {
    "nombre": "Rayo Indumentaria",
    "whatsapp": env("TIENDA_WHATSAPP", default=""),  # ej: 5491155551234 (sin + ni espacios)
    "instagram": env("TIENDA_INSTAGRAM", default=""),  # ej: rayo.indumentaria (sin @)
    "email": env("TIENDA_EMAIL", default=""),
    "direccion": env("TIENDA_DIRECCION", default=""),
    "horarios": env("TIENDA_HORARIOS", default=""),
    "desde": env("TIENDA_DESDE", default=""),  # año en que arrancó la marca
    # Avisos de la barra roja de arriba, separados por "|"
    "avisos": [
        a.strip()
        for a in env(
            "TIENDA_AVISOS",
            default="Envíos a todo el país|Pagá con Mercado Pago o transferencia|Cambios dentro de los 10 días",
        ).split("|")
        if a.strip()
    ],
}

# -----------------------------------------------------------
# Email (recuperar contraseña). Sin EMAIL_URL los mails se muestran en la consola.
# Ejemplo Gmail: EMAIL_URL=submission://usuario%40gmail.com:clave_de_aplicacion@smtp.gmail.com:587
# -----------------------------------------------------------
_email = env.email_url_config(env("EMAIL_URL", default="") or "consolemail://")
EMAIL_BACKEND = _email["EMAIL_BACKEND"]
EMAIL_HOST = _email.get("EMAIL_HOST", "")
EMAIL_PORT = _email.get("EMAIL_PORT", 25)
EMAIL_HOST_USER = _email.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = _email.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _email.get("EMAIL_USE_TLS", False)
EMAIL_USE_SSL = _email.get("EMAIL_USE_SSL", False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Rayo Indumentaria <no-responder@rayo.local>")

# -----------------------------------------------------------
# Accesos
# -----------------------------------------------------------
LOGIN_URL = "accounts:login"
# El admin técnico de Django queda en una dirección poco obvia. El dueño de la
# tienda usa el panel propio (/panel/), al que entra con su email desde el login.
ADMIN_URL = env("ADMIN_URL", default="gestion-interna/").strip("/") + "/"

# -----------------------------------------------------------
# Jazzmin - admin técnico de Django
# -----------------------------------------------------------
JAZZMIN_SETTINGS = {
    "site_title": "Panel Rayo Indumentaria",
    "site_header": "Rayo Indumentaria",
    "site_brand": "Rayo Admin",
    "site_logo": "img/logo.png",
    "site_icon": "img/logo.png",
    "welcome_sign": "Bienvenido al panel de administración de Rayo Indumentaria",
    "copyright": "Rayo Indumentaria",
    "show_sidebar": True,
    "navigation_expanded": True,
    "topmenu_links": [
        {"name": "Inicio", "url": "admin:index", "icon": "fas fa-home"},
        {"name": "Panel de la tienda", "url": "/panel/", "icon": "fas fa-store"},
        {"name": "Ver sitio", "url": "/", "icon": "fas fa-globe"},
        {"name": "Reportes", "url": "/reports/", "icon": "fas fa-chart-line"},
    ],
    "icons": {
        "accounts": "fas fa-users",
        "catalog": "fas fa-tshirt",
        "orders": "fas fa-shopping-cart",
        "payments": "fas fa-credit-card",
        "reports": "fas fa-chart-line",
        "auth": "fas fa-user-shield",
    },
    "order_with_respect_to": ["accounts", "catalog", "orders", "payments", "reports"],
    "hide_models": [
        "accounts.PerfilUsuario",
        "accounts.UsuarioEstado",
        "accounts.Rol",
        "accounts.Funcion",
        "accounts.RolFuncion",
    ],
    "custom_links": {
        "reports": [{"name": "Ver reportes", "url": "/reports/", "icon": "fas fa-chart-line"}],
    },
    "show_ui_builder": False,
    "changeform_format": "horizontal_tabs",
    "language_chooser": False,
}

JAZZMIN_UI_TWEAKS = {
    "theme": "darkly",
    "default_theme_mode": "dark",
    "navbar": "navbar-dark navbar-danger",
    "sidebar": "sidebar-dark-danger",
    "brand_colour": "navbar-danger",
    "accent": "accent-danger",
    "button_classes": {"primary": "btn-danger", "secondary": "btn-dark"},
    "actions_sticky_top": True,
}
