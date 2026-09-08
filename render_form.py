import os
import django
from django.conf import settings

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from expenses.forms import ExpenseForm

form = ExpenseForm()
print(form['receipt'])
