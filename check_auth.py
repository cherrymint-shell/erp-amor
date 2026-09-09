import ast

def check_file(filename):
    with open(filename, 'r') as f:
        source = f.read()
    
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            decorators = [d.id for d in node.decorator_list if isinstance(d, ast.Name)]
            if 'login_required' not in decorators and node.name not in ['login_view', 'api_sii_validate_rut']:
                print(f"Unprotected FBV in {filename}: {node.name}")
        elif isinstance(node, ast.ClassDef):
            bases = [b.id for b in node.bases if isinstance(b, ast.Name)]
            if 'LoginRequiredMixin' not in bases:
                print(f"Unprotected CBV in {filename}: {node.name}")

check_file('expenses/views.py')
