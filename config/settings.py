"""
Settings de base. Les variantes dev/prod (config/settings_dev.py, settings_prod.py)
héritent de ce module.
"""
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Mini chargeur .env sans dépendance : ne surcharge pas les vars déjà définies."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k.strip(), v)


_load_dotenv(BASE_DIR / ".env")

env = os.environ

SECRET_KEY = env.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = env.get("DJANGO_DEBUG", "").lower() in ("1", "true", "yes")
ALLOWED_HOSTS = env.get("ALLOWED_HOSTS", "").split(",")
if not ALLOWED_HOSTS or ALLOWED_HOSTS == [""]:
    ALLOWED_HOSTS = [".vercel.app", "localhost", "127.0.0.1"]
else:
    if ".vercel.app" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(".vercel.app")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # internes
    "accounts",
    "companies",
    "accounting",
    "accounting.annual_reports",
    "assets",
    "documents",
    "contacts",
    "ai",
    "integrations",
    "mailsync",
    "suppliers",
    "purchases",
    "banking",
    "treasury",
    "history_import",
    "billing",
    "admin_backoffice",
    "devspace",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.dark_mount.DarkMountMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.dark_mount.AuthenticatedDarkMiddleware",
    "admin_backoffice.middleware.IPBanMiddleware",
    "admin_backoffice.middleware.AnalyticsMiddleware",
    "admin_backoffice.middleware.DynamicConfigMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.middleware.DemoModeMiddleware",
    "billing.middleware.PlanGateMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "admin_backoffice.middleware.SchemaRetryMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "config" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "billing.context.forfait",
                "companies.context.company_switcher",
                "core.public_theme.public_theme_context",
                "core.public_theme.public_appearance_context",
                "core.context.app_version",
            ],
        },
    },
]

DATABASE_URL = env.get("DATABASE_URL", "")

if DATABASE_URL.startswith(("postgres", "sqlite")):
    from config.dburl import database_from_url

    DATABASES = {"default": database_from_url(DATABASE_URL)}
else:
    # Local sans Postgres : SQLite de secours (migrations OK, RLS non fonctionnelle)
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

# Sessions signées en cookie : stateless, tolère le serverless (pas de table sessions).
SESSION_ENGINE = env.get(
    "SESSION_ENGINE", "django.contrib.sessions.backends.signed_cookies"
)

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"
    },
}
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Modèle user custom. Le mot de passe est haché par Django (jamais en clair).
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# Lien « mot de passe oublié » : 1 heure.
PASSWORD_RESET_TIMEOUT = 60 * 60

# --- Intégrations ---
INPI_TOKEN = env.get("INPI_TOKEN", "")
API_ENTREPRISE_TOKEN = env.get("API_ENTREPRISE_TOKEN", "")

# LLM self-hosté AminiA(vLLM en API OpenAI-compatible)
LLM_BASE_URL = env.get("LLM_BASE_URL", "http://localhost:8000/v1")
LLM_MODEL = env.get("LLM_MODEL", "qwen3-32b-awq")
LLM_API_KEY = env.get("LLM_API_KEY", "not-needed-for-vllm-local")

# Stripe (abonnements clients). Une valeur saisie dans le back-office prime.
STRIPE_SECRET_KEY = env.get("STRIPE_SECRET_KEY", "")
STRIPE_PUBLISHABLE_KEY = env.get("STRIPE_PUBLISHABLE_KEY", "")
STRIPE_WEBHOOK_SECRET = env.get("STRIPE_WEBHOOK_SECRET", "")

# Email. Les réglages d'environnement existent toujours : le back-office
# (SiteConfiguration) les recouvre à la requête dès qu'un compte SMTP est saisi.
# Dev sans SMTP : fichiers dans EMAIL_FILE_PATH. Prod : SMTP (Brevo, Gmail, Postal…).
EMAIL_HOST = env.get("EMAIL_HOST", "")
EMAIL_PORT = int(env.get("EMAIL_PORT", "587") or 587)
EMAIL_HOST_USER = env.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_USE_TLS = (not EMAIL_USE_SSL) and EMAIL_PORT != 25 and env.get("EMAIL_USE_TLS", "1") != "0"
if env.get("EMAIL_BACKEND"):
    EMAIL_BACKEND = env.get("EMAIL_BACKEND")
elif DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = BASE_DIR / "email_outbox"
    EMAIL_FILE_PATH.mkdir(exist_ok=True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
DEFAULT_FROM_EMAIL = env.get("DEFAULT_FROM_EMAIL", "no-reply@roadrunner-solutions.fr")
SITE_NAME = "Road Runner Solutions"
LOGIN_URL = "/compte/"


# --- Déploiement (Render / Railway / VPS) ---
CSRF_TRUSTED_ORIGINS = [
    "https://rrs-sandy.vercel.app",
] + [
    o.strip() for o in env.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# La coque vocale charge l'application dans une iframe de même origine.
X_FRAME_OPTIONS = "SAMEORIGIN"
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "handlers": {"console": {"class": "logging.StreamHandler"}},
        "root": {"handlers": ["console"], "level": "INFO"},
    }

# Inscription : False (défaut) crée l'utilisateur, la société et ouvre le cockpit
# dès la validation du formulaire. True exige le lien email ; le SMS reste
# un crochet (aucun fournisseur) dans accounts/verification.py.
def _as_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


SIGNUP_VERIFICATION_ENABLED = _as_bool(env.get("SIGNUP_VERIFICATION_ENABLED", "0"))

# --- API Sirene INSEE (api.insee.fr/api-sirene/3.11) ---
INSEE_API_KEY = env.get("INSEE_API_KEY", "")
INSEE_CLIENT_ID = env.get("INSEE_CLIENT_ID", "")
INSEE_CLIENT_SECRET = env.get("INSEE_CLIENT_SECRET", "")
INSEE_TOKEN = env.get("INSEE_TOKEN", "")  # jeton direct (dev/tests)

# --- Connecteur e-mail comptable (mailsync) ---
# Client OAuth2 Google (Console Google Cloud → API Gmail activée).
GOOGLE_CLIENT_ID = env.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = env.get("GOOGLE_CLIENT_SECRET", "")
# Clé dédiée au chiffrement des jetons. Vide = dérivée de DJANGO_SECRET_KEY.
MAILSYNC_ENCRYPTION_KEY = env.get("MAILSYNC_ENCRYPTION_KEY", "")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "roadrunner",
    }
}

# --- Agent vocal Aminia (SIP / VoIP) ---
VOICE_SIP_HOST = env.get("VOICE_SIP_HOST", "")
VOICE_SIP_WS_PATH = env.get("VOICE_SIP_WS_PATH", "/ws")
VOICE_SIP_WS_PORT = env.get("VOICE_SIP_WS_PORT", "5060")
VOICE_SIP_EXT = env.get("VOICE_SIP_EXT", "2000")      # poste affiché
VOICE_SIP_USER = env.get("VOICE_SIP_USER", "2000")         # identifiant SIP (ex. 20000)
VOICE_SIP_PASSWORD = env.get("VOICE_SIP_PASSWORD", "")
VOICE_SIP_CALLEE = env.get("VOICE_SIP_CALLEE", "9999")  # poste appelé
VOICE_AGENT_NAME = env.get("VOICE_AGENT_NAME", "Aminia")
# Salle Jitsi de l'espace développeurs (visio + partage d'écran).
AMINIA_DEV_JITSI_ROOM = env.get("AMINIA_DEV_JITSI_ROOM", "AminiaDevRoadRunnerSolutions")

# Agent vocal Grok (xAI Realtime). La clé reste sur le serveur :
# le navigateur ne reçoit qu'un jeton éphémère.
# Le chat texte peut aussi pointer vers xAI si le back-office le choisit.
XAI_API_KEY = env.get("XAI_API_KEY", "")
XAI_TEXT_MODEL = env.get("XAI_TEXT_MODEL", "grok-3")
XAI_VOICE_MODEL = env.get("XAI_VOICE_MODEL", "grok-voice-latest")
XAI_VOICE = env.get("XAI_VOICE", "eve")
ELEVENLABS_API_KEY = env.get("ELEVENLABS_API_KEY", "")
AI_TEXT_PROVIDER = env.get("AI_TEXT_PROVIDER", "qwen")


# Shared server-to-server secret for the VocalIA demonstration agent.
VOCALIA_API_TOKEN = env.get("VOCALIA_API_TOKEN", "")
