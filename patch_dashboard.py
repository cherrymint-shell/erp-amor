import re

with open('templates/expenses/dashboard.html', 'r') as f:
    html = f.read()

json_scripts = """
<!-- Datos inyectados de forma segura contra XSS -->
{{ category_labels_json|json_script:"cat-labels-data" }}
{{ category_data_json|json_script:"cat-data-data" }}
{{ project_labels_json|json_script:"proj-labels-data" }}
{{ project_data_json|json_script:"proj-data-data" }}

<script>
"""

html = html.replace('<script>', json_scripts, 1)

html = html.replace("const catLabels = JSON.parse('{{ category_labels_json|safe }}');", "const catLabels = JSON.parse(document.getElementById('cat-labels-data').textContent);")
html = html.replace("const catData = JSON.parse('{{ category_data_json|safe }}');", "const catData = JSON.parse(document.getElementById('cat-data-data').textContent);")
html = html.replace("const projLabels = JSON.parse('{{ project_labels_json|safe }}');", "const projLabels = JSON.parse(document.getElementById('proj-labels-data').textContent);")
html = html.replace("const projData = JSON.parse('{{ project_data_json|safe }}');", "const projData = JSON.parse(document.getElementById('proj-data-data').textContent);")

with open('templates/expenses/dashboard.html', 'w') as f:
    f.write(html)
