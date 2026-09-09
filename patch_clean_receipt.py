import re

with open('expenses/forms.py', 'r') as f:
    content = f.read()

replacement = """    def clean_receipt(self):
        files = self.files.getlist('receipt')
        import magic
        for f in files:
            # Check extension
            import os
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in ['.pdf', '.png', '.jpg', '.jpeg']:
                raise forms.ValidationError(f"El archivo '{f.name}' no tiene una extensión permitida (PDF, PNG, JPG, JPEG).")
                
            # Check real MIME type using python-magic
            # Read first 2048 bytes for signature
            file_header = f.read(2048)
            f.seek(0)
            mime_type = magic.from_buffer(file_header, mime=True)
            
            allowed_mimes = ['application/pdf', 'image/png', 'image/jpeg']
            if mime_type not in allowed_mimes:
                raise forms.ValidationError(f"El contenido de '{f.name}' es malicioso o inválido (Detectado: {mime_type}).")
                
        return self.cleaned_data.get('receipt')"""

content = re.sub(r'    def clean_receipt\(self\):.*?return self\.cleaned_data\.get\(\'receipt\'\)', replacement, content, flags=re.DOTALL)

with open('expenses/forms.py', 'w') as f:
    f.write(content)
