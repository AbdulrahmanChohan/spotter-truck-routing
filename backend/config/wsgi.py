import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

# Expose `app` alias for Vercel Python/WSGI entrypoint detection alongside `application`.
app = application
