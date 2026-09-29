"""
Split storage backends for EFINTEL ERP.

- SupabaseS3Storage   : for images/media uploaded by users (Document.file).
                        Supabase bucket allows image/* MIME types.
- LocalImportStorage  : for Excel import/export files that Supabase rejects.
                        Files are stored on the local filesystem inside MEDIA_ROOT.
"""
import mimetypes
import os
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from storages.backends.s3boto3 import S3Boto3Storage

# ---------------------------------------------------------------------------
# MIME-type helper
# ---------------------------------------------------------------------------
EXTRA_MIMETYPES = {
    '.png':  'image/png',
    '.jpg':  'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif':  'image/gif',
    '.webp': 'image/webp',
    '.svg':  'image/svg+xml',
    '.pdf':  'application/pdf',
}


def _guess_mime(name: str) -> str:
    ext = os.path.splitext(name)[-1].lower()
    if ext in EXTRA_MIMETYPES:
        return EXTRA_MIMETYPES[ext]
    guessed, _ = mimetypes.guess_type(name)
    # If the type is not image/* or PDF, fall back to image/png
    # so Supabase (image-only bucket) does not reject the upload.
    if guessed and (guessed.startswith('image/') or guessed == 'application/pdf'):
        return guessed
    return 'image/png'


# ---------------------------------------------------------------------------
# S3 backend for user-uploaded media (images / evidences)
# ---------------------------------------------------------------------------
class SupabaseS3Storage(S3Boto3Storage):
    """
    Uploads files to Supabase Storage (S3-compatible).
    Injects the correct Content-Type per file so Supabase accepts the upload.
    Only suitable for image/media files given the bucket policy on media-efi.
    """
    def _save(self, name: str, content):
        self.object_parameters = dict(self.object_parameters or {})
        self.object_parameters['ContentType'] = _guess_mime(name)
        return super()._save(name, content)


# ---------------------------------------------------------------------------
# Local filesystem backend for Excel imports/exports
# ---------------------------------------------------------------------------
class LocalImportStorage(FileSystemStorage):
    """
    Stores Excel import/export files on the local filesystem under MEDIA_ROOT.
    Used by ExpenseImportJob.source_file and ExpenseImportJob.result_file
    because the Supabase bucket policy rejects application/vnd.* MIME types.
    """
    def __init__(self, *args, **kwargs):
        location = kwargs.pop('location', None) or (
            settings.MEDIA_ROOT if hasattr(settings, 'MEDIA_ROOT') else 'media'
        )
        base_url = kwargs.pop('base_url', None) or '/media/'
        super().__init__(location=location, base_url=base_url, *args, **kwargs)
