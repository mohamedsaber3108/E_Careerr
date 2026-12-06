"""
Default file storage that keeps private uploads outside MEDIA_ROOT.

CVs, application CV snapshots, company-claim documents and student evidence are written under PRIVATE_MEDIA_ROOT
(nginx never serves it). Everything else (avatars, logos, the media library) stays in MEDIA_ROOT as before.
File names keep their folder prefix ("cvs/2026/12/x.pdf"), so no model field or migration changes. Reads look in the
private folder first and fall back to the old public path, so files uploaded before this change still open.
"""
import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage

PRIVATE_PREFIXES = ("cvs/", "application_cvs/", "company_claim_documents/", "student_evidence/")


def is_private_name(name: str) -> bool:
    return str(name or "").replace("\\", "/").lstrip("/").startswith(PRIVATE_PREFIXES)


def private_storage() -> FileSystemStorage:
    return FileSystemStorage(location=str(settings.PRIVATE_MEDIA_ROOT), base_url=None)


class PrivateRoutingStorage(FileSystemStorage):
    def _for_read(self, name):
        if is_private_name(name):
            private = private_storage()
            if private.exists(name):
                return private
        return super()

    def _for_write(self, name):
        return private_storage() if is_private_name(name) else super()

    def get_available_name(self, name, max_length=None):
        return self._for_write(name).get_available_name(name, max_length=max_length)

    def _save(self, name, content):
        return self._for_write(name)._save(name, content)

    def _open(self, name, mode="rb"):
        return self._for_read(name)._open(name, mode)

    def exists(self, name):
        if is_private_name(name):
            return private_storage().exists(name) or super().exists(name)
        return super().exists(name)

    def path(self, name):
        return self._for_read(name).path(name)

    def size(self, name):
        return self._for_read(name).size(name)

    def get_modified_time(self, name):
        return self._for_read(name).get_modified_time(name)

    def delete(self, name):
        if is_private_name(name):
            private = private_storage()
            if private.exists(name):
                return private.delete(name)
        return super().delete(name)

    def private_path_for(self, name) -> str:
        """Where a private name is (or would be) stored, whichever folder holds it now."""
        return os.path.join(str(settings.PRIVATE_MEDIA_ROOT), name)
