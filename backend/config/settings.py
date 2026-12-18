from pathlib import Path
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*" if DEBUG else "").split(",")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "local-only-change-me")
if not DEBUG and SECRET_KEY == "local-only-change-me":
    raise RuntimeError("DJANGO_SECRET_KEY must be set outside local development.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "whitenoise.runserver_nostatic",
    "rest_framework",
    "corsheaders",
    "apps.journeys",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.journeys.security.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "frontend_dist"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.debug",
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
DATABASE_URL = os.environ.get("DATABASE_URL")
DATABASE_SECRET_ARN = os.environ.get("DATABASE_SECRET_ARN")
DATABASE_IAM_AUTH = os.environ.get("DATABASE_IAM_AUTH", "false").lower() == "true"
if DATABASE_SECRET_ARN and not DATABASE_IAM_AUTH:
    import json
    import boto3
    secret_value = boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION", "ap-south-1")).get_secret_value(SecretId=DATABASE_SECRET_ARN)["SecretString"]
    try:
        DATABASE_URL = json.loads(secret_value)["DATABASE_URL"]
    except (json.JSONDecodeError, KeyError):
        DATABASE_URL = secret_value
if DATABASE_URL:
    import dj_database_url
    database_config = dj_database_url.parse(DATABASE_URL, conn_max_age=60, ssl_require=not DEBUG)
    if DATABASE_IAM_AUTH:
        database_config["ENGINE"] = "config.db.backends.postgresql"
        database_config["OPTIONS"] = {
            **database_config.get("OPTIONS", {}),
            "sslmode": "verify-full",
            "sslrootcert": os.environ.get("RDS_CA_BUNDLE", "/etc/pki/tls/certs/rds-ca-bundle.pem"),
        }
    DATABASES = {"default": database_config}
else:
    if not DEBUG and os.environ.get("RAKSHAK_ALLOW_EPHEMERAL_SQLITE", "false").lower() != "true":
        raise RuntimeError("Configure DATABASE_URL for durable production storage.")
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": Path(os.environ.get("RAKSHAK_DB_PATH", str(BASE_DIR / "db.sqlite3")))} }
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "frontend_dist"] if (BASE_DIR / "frontend_dist").exists() else []
STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
if DEBUG:
    REST_FRAMEWORK = {"DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"]}
else:
    REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": ["apps.journeys.authentication.CognitoAccessTokenAuthentication"],
        "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    }
CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
CORS_ALLOWED_ORIGINS += [x for x in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",") if x]
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_HEADERS = ["accept", "authorization", "content-type", "origin", "user-agent", "x-csrftoken", "x-requested-with"]
CORS_ALLOW_METHODS = ["DELETE", "GET", "OPTIONS", "PATCH", "POST", "PUT"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

LOGGING = {"version":1,"disable_existing_loggers":False,"handlers":{"console":{"class":"logging.StreamHandler"}},"loggers":{"django.request":{"handlers":["console"],"level":"ERROR","propagate":False}}}
