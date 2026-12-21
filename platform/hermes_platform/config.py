"""环境配置：一份 .env 变量命名规则 HERMES_<FIELD>，不引入额外依赖。"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:  # 配置错误要早失败，不要静默回退
        raise ValueError(f"环境变量 {name}={raw!r} 不是整数") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"环境变量 {name}={raw!r} 不是数字") from exc


@dataclass(frozen=True)
class Settings:
    """全服务共用配置。字段名即 HERMES_<FIELD 大写> 环境变量名。"""

    env: str = "dev"
    service_name: str = "hermes"
    database_url: str = "sqlite:///./data/hermes.db"
    warehouse_path: str = "./data/warehouse.duckdb"
    audit_db_path: str = ":memory:"
    rate_limit_per_min: int = 60
    sql_timeout_s: float = 2.0
    sql_max_rows: int = 100
    dead_letter_db_path: str = ":memory:"
    request_id_header: str = "x-request-id"
    role_header: str = "x-hermes-role"

    @classmethod
    def from_env(cls, prefix: str = "HERMES_") -> Settings:
        defaults = cls()
        return cls(
            env=_env(prefix + "ENV", defaults.env),
            service_name=_env(prefix + "SERVICE_NAME", defaults.service_name),
            database_url=_env(prefix + "DATABASE_URL", defaults.database_url),
            warehouse_path=_env(prefix + "WAREHOUSE_PATH", defaults.warehouse_path),
            audit_db_path=_env(prefix + "AUDIT_DB_PATH", defaults.audit_db_path),
            rate_limit_per_min=_env_int(prefix + "RATE_LIMIT_PER_MIN", defaults.rate_limit_per_min),
            sql_timeout_s=_env_float(prefix + "SQL_TIMEOUT_S", defaults.sql_timeout_s),
            sql_max_rows=_env_int(prefix + "SQL_MAX_ROWS", defaults.sql_max_rows),
            dead_letter_db_path=_env(prefix + "DEAD_LETTER_DB_PATH", defaults.dead_letter_db_path),
            request_id_header=_env(prefix + "REQUEST_ID_HEADER", defaults.request_id_header),
            role_header=_env(prefix + "ROLE_HEADER", defaults.role_header),
        )


def get_settings() -> Settings:
    return Settings.from_env()
