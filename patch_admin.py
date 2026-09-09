import re

def update_admin(filepath):
    with open(filepath, 'r') as f:
        content = f.read()
    
    if "from simple_history.admin import SimpleHistoryAdmin" not in content:
        content = "from simple_history.admin import SimpleHistoryAdmin\n" + content
        content = content.replace("admin.ModelAdmin", "SimpleHistoryAdmin")
        
        with open(filepath, 'w') as f:
            f.write(content)

update_admin('expenses/admin.py')
update_admin('procurement/admin.py')
