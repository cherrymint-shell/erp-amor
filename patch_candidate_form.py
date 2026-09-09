import re

with open('templates/talent/candidate_form.html', 'r') as f:
    html = f.read()

replacement_1 = "{{ regions_json|json_script:'regions-data' }}\n<script>"
html = html.replace('<script>', replacement_1, 1)

replacement_2 = "const data = JSON.parse(document.getElementById('regions-data').textContent);"
html = html.replace("const data = {{ regions_json|safe }};", replacement_2)

with open('templates/talent/candidate_form.html', 'w') as f:
    f.write(html)
