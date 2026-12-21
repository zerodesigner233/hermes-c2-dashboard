"""hermes_platform —— K0 企业内核（共享底座，全仓库只此一份）。

原规划里 K0 要嵌入 B1/A1/C1/C2/A2 每个项目；在 hermes 单仓库里收拢为唯一实现：
config / errors / rbac / audit / logging / metrics / retry(死信+限流) / idempotency。
所有服务（ingest、warehouse、copilot、portal、plugins_kb、audio_analyzer）直接 import，
不再各自复制一份。
"""

__version__ = "0.1.0"

from .config import Settings, get_settings  # noqa: F401
from .errors import HermesError  # noqa: F401
