from pathlib import Path
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', extra='ignore')
    database_url: str = 'postgresql+asyncpg://legaltech:legaltech_local@localhost:5432/legaltech'
    allow_sqlite_fallback: bool = True
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    auto_ingest_on_startup: bool = True
    llm_provider: Literal['finetuned', 'demo'] = 'finetuned'
    finetuned_base_model: str = 'Qwen/Qwen2.5-0.5B-Instruct'
    finetuned_adapter_path: str = str(ROOT / 'artifacts' / 'legal-lora' / 'adapter')
    finetuned_device: str = 'auto'
    finetuned_max_new_tokens: int = Field(default=1024, ge=64, le=4096)
    finetuned_max_input_tokens: int = Field(default=6144, ge=512, le=16384)
    finetuned_cpu_threads: int = Field(default=4, ge=1, le=32)
    finetuned_timeout_seconds: int = Field(default=180, ge=5, le=900)
    chat_store_history: bool = False
    openai_api_key: str = ''  # Chỉ dùng nếu người quản trị tự chọn EMBEDDING_MODE=openai.
    embedding_mode: Literal['mock', 'openai', 'ollama'] = 'mock'
    embedding_model: str = 'bge-m3'
    ollama_api_url: str = 'http://127.0.0.1:11434'
    cors_origins: list[str] = ['http://localhost:3000', 'http://127.0.0.1:3000']

settings = Settings()
