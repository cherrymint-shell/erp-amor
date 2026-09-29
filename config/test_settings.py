"""Isolated tests: never use the database or storage from the local .env."""
import os
os.environ.update(DEBUG='True', USE_S3='False', AXES_ENABLED='False', DIRECT_URL='')
os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'sqlite:///:memory:')
from .settings import *
DATABASES.pop('direct', None)
DATABASES['default']['CONN_MAX_AGE'] = 0
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
STORAGES['staticfiles']['BACKEND'] = 'django.contrib.staticfiles.storage.StaticFilesStorage'
MEDIA_ROOT = '/tmp/efintel-test-media'
LOGGING = {'version': 1, 'disable_existing_loggers': False, 'handlers': {'null': {'class': 'logging.NullHandler'}}, 'root': {'handlers': ['null']}}
TAX_API_ENABLED = False
