from collections.abc import Mapping

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.settings import api_settings
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    fields = {}
    if response.status_code == status.HTTP_404_NOT_FOUND:
        code = "not_found"
        message = "找不到指定的資源。"
    elif isinstance(exc, ValidationError):
        code = "validation_error"
        message = "請檢查輸入欄位"
        fields = response.data
        if not isinstance(fields, Mapping):
            fields = {api_settings.NON_FIELD_ERRORS_KEY: fields}
    else:
        detail = response.data.get("detail") if isinstance(response.data, Mapping) else None
        code = getattr(detail, "code", "request_error")
        message = str(detail) if detail else "無法處理請求。"
        if code == "permission_denied":
            message = "無法執行此操作。請檢查權限與 CSRF 權杖。"

    response.data = {"code": code, "message": message, "fields": fields}
    return response
