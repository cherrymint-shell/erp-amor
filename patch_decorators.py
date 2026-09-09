with open('expenses/decorators.py', 'r') as f:
    content = f.read()

replacement = """def role_required(*group_names):
    \"\"\"Decorator that checks if the user belongs to at least one of the specified groups.\"\"\"
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)
            user_groups = request.user.groups.values_list('name', flat=True)
            if any(group in user_groups for group in group_names):
                return view_func(request, *args, **kwargs)
            messages.error(request, 'No tienes permisos para acceder a esta sección.')
            return redirect('dashboard')
        return wrapper
    return decorator"""

import re
content = re.sub(r'def role_required.*?return decorator', replacement, content, flags=re.DOTALL)

with open('expenses/decorators.py', 'w') as f:
    f.write(content)
