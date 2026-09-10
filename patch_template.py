import re

with open('templates/expenses/expense_list.html', 'r') as f:
    content = f.read()

# Add Import/Export buttons near the "Nuevo Gasto" button
buttons_html = """
        <div style="display: flex; gap: 0.5rem; align-items: center;">
            <a href="#" onclick="document.getElementById('importModal').style.display='flex'; return false;" style="background: white; border: 1px solid var(--efintel-blue); color: var(--efintel-blue); padding: 0.5rem 1rem; border-radius: 6px; font-weight: 500; font-size: 0.9rem; text-decoration: none; display: flex; align-items: center; gap: 0.5rem; transition: all 0.2s;">
                <i data-lucide="upload" style="width: 16px; height: 16px;"></i>
                Importar Excel
            </a>
            
            <div x-data="{ open: false }" style="position: relative;">
                <button @click="open = !open" style="background: white; border: 1px solid #10b981; color: #10b981; padding: 0.5rem 1rem; border-radius: 6px; font-weight: 500; font-size: 0.9rem; cursor: pointer; display: flex; align-items: center; gap: 0.5rem; transition: all 0.2s;">
                    <i data-lucide="download" style="width: 16px; height: 16px;"></i>
                    Exportar Excel
                </button>
                <div x-show="open" @click.away="open = false" style="display:none; position: absolute; right: 0; margin-top: 0.5rem; width: 220px; background: white; border-radius: 6px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1); border: 1px solid #e2e8f0; z-index: 50;" :style="{ display: open ? 'block' : 'none' }">
                    <a href="{% url 'export_expenses_excel' %}" style="display: block; padding: 0.75rem 1rem; color: var(--efintel-petroleum); text-decoration: none; font-size: 0.85rem; border-bottom: 1px solid #f1f5f9;">Exportar General (Todos)</a>
                    <div style="padding: 0.5rem 1rem; font-size: 0.75rem; color: #64748b; background: #f8fafc; font-weight: 600;">Por Categoría:</div>
                    <div style="max-height: 200px; overflow-y: auto;">
                        {% for cat in category_filter %}
                            <a href="{% url 'export_expenses_excel' %}?category_id={{ cat.id }}" style="display: block; padding: 0.5rem 1rem; color: #475569; text-decoration: none; font-size: 0.85rem; hover: background: #f1f5f9;">- {{ cat.name }}</a>
                        {% endfor %}
                    </div>
                </div>
            </div>
            
            <a href="{% url 'expense_create' %}" class="btn-primary" style="text-decoration:none;">
                <i data-lucide="plus" style="width: 18px; height: 18px;"></i>
                Nuevo Gasto
            </a>
        </div>
"""

content = re.sub(
    r'<a href="{% url \'expense_create\' %}" class="btn-primary".*?</a>',
    buttons_html,
    content,
    flags=re.DOTALL
)

# Add Modal at the end of the body block
modal_html = """
    <!-- Import Modal -->
    <div id="importModal" style="display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.5); z-index:9999; justify-content:center; align-items:center;">
        <div style="background:white; padding:2rem; border-radius:8px; width:100%; max-width:500px; box-shadow:0 10px 15px -3px rgba(0,0,0,0.1);">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1.5rem;">
                <h3 style="margin:0; color:var(--efintel-petroleum); font-size:1.25rem;">Importar Gastos (Excel)</h3>
                <button onclick="document.getElementById('importModal').style.display='none'" style="background:none; border:none; cursor:pointer; color:#64748b;">
                    <i data-lucide="x"></i>
                </button>
            </div>
            
            <div style="background:#f8fafc; padding:1rem; border-radius:6px; margin-bottom:1.5rem; border:1px solid #e2e8f0;">
                <h4 style="margin:0 0 0.5rem 0; font-size:0.9rem; color:#334155;">Instrucciones:</h4>
                <ol style="margin:0; padding-left:1.5rem; font-size:0.85rem; color:#475569;">
                    <li>Descargue la <a href="{% url 'download_excel_template' %}" style="color:var(--efintel-blue); font-weight:600; text-decoration:none;">Plantilla Base (.xlsx)</a>.</li>
                    <li>Rellene los datos siguiendo el formato. No modifique los encabezados.</li>
                    <li>Suba el archivo modificado aquí abajo.</li>
                </ol>
            </div>
            
            <form method="post" action="{% url 'import_expenses_excel' %}" enctype="multipart/form-data">
                {% csrf_token %}
                <div style="margin-bottom:1.5rem;">
                    <label style="display:block; font-size:0.85rem; font-weight:600; color:#334155; margin-bottom:0.5rem;">Archivo Excel (.xlsx, .xls)</label>
                    <input type="file" name="excel_file" accept=".xlsx, .xls" required style="width:100%; padding:0.5rem; border:1px solid #cbd5e1; border-radius:4px; font-size:0.9rem;">
                </div>
                <div style="display:flex; justify-content:flex-end; gap:0.75rem;">
                    <button type="button" onclick="document.getElementById('importModal').style.display='none'" style="padding:0.5rem 1rem; background:white; border:1px solid #cbd5e1; border-radius:4px; color:#475569; cursor:pointer; font-weight:500;">Cancelar</button>
                    <button type="submit" style="padding:0.5rem 1rem; background:var(--efintel-blue); border:none; border-radius:4px; color:white; cursor:pointer; font-weight:500;">Importar Datos</button>
                </div>
            </form>
        </div>
    </div>
"""

content = content.replace("{% endblock %}", modal_html + "\n{% endblock %}")

with open('templates/expenses/expense_list.html', 'w') as f:
    f.write(content)

