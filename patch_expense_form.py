with open('templates/expenses/expense_form.html', 'r') as f:
    html = f.read()

replacement = "{{ regions_communes_json|json_script:'regions-communes-data' }}"
html = html.replace('<script id="regions-communes-data" type="application/json">\n    {{ regions_communes_json|safe }}\n</script>', replacement)

with open('templates/expenses/expense_form.html', 'w') as f:
    f.write(html)
