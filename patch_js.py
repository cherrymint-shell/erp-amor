import re

with open('templates/expenses/expense_form.html', 'r') as f:
    html = f.read()

# I will just remove the whole DataTransfer logic and make the input visible but styled, 
# because it's much more reliable across all browsers.

replacement = """
                <!-- Simple & Reliable File Upload -->
                <div style="margin-bottom: 0.75rem;">
                    <label for="id_receipt" style="display:block; font-size: 0.85rem; font-weight: 600; color: var(--efintel-petroleum); margin-bottom: 0.5rem;">
                        Adjuntar Evidencia(s) (Boleta / Factura)
                    </label>
                    <div style="border: 2px dashed var(--efintel-blue); border-radius: 6px; padding: 1.5rem; background: #f8fafc;">
                        {{ form.receipt }}
                        <div style="margin-top: 0.5rem; font-size: 0.7rem; color: var(--efintel-gray);">
                            Formatos aceptados: PDF, PNG, JPG, JPEG. Puede seleccionar múltiples archivos manteniendo presionada la tecla Ctrl (o Cmd en Mac).
                        </div>
                    </div>
                </div>
                
                {% if form.receipt.errors %}<div style="color: var(--efintel-danger); font-size: 0.75rem; margin-top: 4px;">{{ form.receipt.errors }}</div>{% endif %}
"""

# Let's replace the drop-zone HTML
html = re.sub(
    r'<!-- Drag and Drop Zone Container -->.*?<div id="new-files-list".*?</div>\s*{% if form\.receipt\.errors %}.*?{% endif %}',
    replacement,
    html,
    flags=re.DOTALL
)

# And remove the DataTransfer JS
js_removal = r"// Client-side Upload File Deletion Queue using DataTransfer \+ Drag and Drop.*?const toggleNewVendor"
html = re.sub(js_removal, "const toggleNewVendor", html, flags=re.DOTALL)

with open('templates/expenses/expense_form.html', 'w') as f:
    f.write(html)

