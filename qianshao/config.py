from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="QS_", env_file=ROOT / ".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT / 'data' / 'qianshao.db'}"
    # 库里还没有任何账号时，用这组用户名 / 密码创建第一个管理员；之后在后台「用户与权限」里管理
    admin_user: str = "admin"
    admin_password: str = ""
    cookie_secure: bool = False  # 部署在 HTTPS 后面时设为 true，登录 Cookie 只走加密连接

    user_agent: str = "GuardBot/0.1 (+https://example.com/bot)"
    request_timeout: float = 20.0
    domain_delay_sec: float = 2.0
    gdelt_delay_sec: float = 6.0
    worker_interval_min: int = 30
    max_items_per_source: int = 60
    newsdata_api_key: SecretStr = SecretStr("")
    newsdata_pages_per_source: int = Field(default=2, ge=1)

    llm_enabled: bool = False
    llm_provider: str = "claude"  # claude | deepseek | qwen
    llm_model: str = ""  # 留空用供应商默认：claude-opus-5-5 / deepseek-flash
    # key 可以写在项目根目录的 .env 里。Claude 的 key 为空时由 SDK 按环境变量 / 本地登录凭证自行解析
    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")
    deepseek_api_key: str = Field(default="", validation_alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = "https://api.deepseek.com"
    qwen_api_key: str = Field(default="", validation_alias=AliasChoices("QS_QWEN_API_KEY", "DASHSCOPE_API_KEY"))
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_max_chars: int = 20000

    # 知识库向量检索：off 关闭；local 用本机 fastembed 模型（数据不出机器）；api 用 OpenAI 兼容接口
    embedding_provider: str = "off"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_base_url: str = ""
    embedding_api_key: str = Field(default="", validation_alias="EMBEDDING_API_KEY")
    webhook_url: str = ""
    webhook_format: str = "wecom"  # wecom | dingtalk | feishu | json

    freshness_days: int = 30
    web_dir: Path = ROOT / "web"


@lru_cache
def get_settings() -> Settings:
    return Settings()
