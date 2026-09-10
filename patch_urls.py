import re

with open('expenses/urls.py', 'r') as f:
    content = f.read()

urls_to_add = """
    path('exportar-csv/', views.export_expenses_csv, name='export_expenses_csv'),
    path('exportar-excel/', views.export_expenses_excel, name='export_expenses_excel'),
    path('importar-excel/', views.import_expenses_excel, name='import_expenses_excel'),
    path('plantilla-excel/', views.download_excel_template, name='download_excel_template'),
"""

content = content.replace("path('exportar-csv/', views.export_expenses_csv, name='export_expenses_csv'),", urls_to_add)

with open('expenses/urls.py', 'w') as f:
    f.write(content)

