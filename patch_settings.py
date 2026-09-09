with open('config/settings.py', 'r') as f:
    content = f.read()

# Add to INSTALLED_APPS
if "'axes'" not in content:
    content = content.replace(
        "'django.contrib.staticfiles',",
        "'django.contrib.staticfiles',\n    'axes',\n    'simple_history',"
    )

# Add to MIDDLEWARE
if "'axes.middleware.AxesMiddleware'" not in content:
    content = content.replace(
        "'django.middleware.security.SecurityMiddleware',",
        "'django.middleware.security.SecurityMiddleware',\n    'simple_history.middleware.HistoryRequestMiddleware',"
    )
    content = content.replace(
        "'django.contrib.auth.middleware.AuthenticationMiddleware',",
        "'django.contrib.auth.middleware.AuthenticationMiddleware',\n    'axes.middleware.AxesMiddleware',"
    )

# Add Axes settings
if "AUTHENTICATION_BACKENDS" not in content:
    content += "\n# Axes Authentication Backends\nAUTHENTICATION_BACKENDS = [\n    'axes.backends.AxesBackend',\n    'django.contrib.auth.backends.ModelBackend',\n]\n"
    content += "AXES_FAILURE_LIMIT = 5\nAXES_COOLOFF_TIME = 1\nAXES_LOCKOUT_TEMPLATE = 'axes/lockout.html'\n"

with open('config/settings.py', 'w') as f:
    f.write(content)
