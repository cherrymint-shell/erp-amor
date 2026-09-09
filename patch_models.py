import re

def add_history(filepath):
    with open(filepath, 'r') as f:
        content = f.read()
    
    if "from simple_history.models import HistoricalRecords" not in content:
        content = "from simple_history.models import HistoricalRecords\n" + content
        
    def replace_model(model_name, text):
        return re.sub(
            rf'(class {model_name}\(.*?:\n(?:\s+.*?\n)+)',
            r'\1    history = HistoricalRecords()\n',
            text
        )
    
    if filepath == 'expenses/models.py':
        content = replace_model('Expense', content)
        content = replace_model('Project', content)
    elif filepath == 'procurement/models.py':
        content = replace_model('PurchaseOrder', content)
        
    with open(filepath, 'w') as f:
        f.write(content)

add_history('expenses/models.py')
add_history('procurement/models.py')
