import os
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import Client
from django.contrib.auth.models import User
from expenses.models import Project, Category
from django.core.files.uploadedfile import SimpleUploadedFile

c = Client()
user = User.objects.first()
c.force_login(user)

proj = Project.objects.filter(parent__parent__isnull=False).first()
cat = Category.objects.filter(children__isnull=True).first()

file = SimpleUploadedFile("test_receipt.pdf", b"file_content", content_type="application/pdf")

data = {
    'project': proj.id if proj else '',
    'category': cat.id if cat else '',
    'amount_clp': '1000',
    'tax_type': 'IVA_19',
    'date': '2026-09-09',
    'description': 'Test upload',
    'responsible_person': user.id,
    'currency': 'CLP',
    'receipt': file
}

response = c.post('/gastos/nuevo/', data)
print(f"Status Code: {response.status_code}")
if response.status_code != 302:
    print(response.content.decode())
else:
    from expenses.models import Document
    print(f"Documents in DB: {Document.objects.count()}")

