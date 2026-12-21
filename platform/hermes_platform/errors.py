"""统一错误语义（对齐 A1 工具错误码，供 API / executor / 评审共用）。"""
from __future__ import annotations


class HermesError(Exception):
    """所有业务错误的基类。code 写进响应与审计，http_status 给 API 层。"""

    code = "INTERNAL"
    http_status = 500

    def __init__(self, message: str = "", **details):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.details = details

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "http_status": self.http_status,
            "details": self.details,
        }


class InvalidParamError(HermesError):
    code = "INVALID_PARAM"
    http_status = 422


class TemplateNotFoundError(HermesError):
    code = "TEMPLATE_NOT_FOUND"
    http_status = 404


class QueryTimeoutError(HermesError):
    code = "TIMEOUT"
    http_status = 504


class DbUnavailableError(HermesError):
    code = "DB_UNAVAILABLE"
    http_status = 503


class NoEvidenceError(HermesError):
    """没有可引用的证据 —— 调方应走拒答模板而不是编答案。"""

    code = "NO_EVIDENCE"
    http_status = 200


class PermissionDeniedError(HermesError):
    code = "PERMISSION_DENIED"
    http_status = 403


class RateLimitedError(HermesError):
    code = "RATE_LIMITED"
    http_status = 429


class ParseError(HermesError):
    """采集/解析失败，进死信前的统一异常。"""

    code = "PARSE_FAILED"
    http_status = 422
