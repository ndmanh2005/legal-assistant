"""Local inference for this project's fine-tuned LoRA adapter.

The base model alone is never used as the website's generation fallback. A
trained adapter must exist before this service can generate an answer.
"""
import asyncio
import json
import threading
from importlib.util import find_spec
from pathlib import Path

from app.core.config import ROOT, settings


class FineTunedModelUnavailable(RuntimeError):
    pass


class FineTunedGenerator:
    def __init__(self) -> None:
        configured_path = Path(settings.finetuned_adapter_path)
        self.adapter_path = configured_path if configured_path.is_absolute() else ROOT / configured_path
        self._model = None
        self._device = 'cpu'
        self._tokenizer = None
        self._load_lock = threading.Lock()
        self._generate_lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return self.unavailable_reason is None

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def base_cached(self) -> bool:
        """Check pinned local files without making network requests or loading torch."""
        if find_spec('huggingface_hub') is None:
            return False
        try:
            from huggingface_hub import try_to_load_from_cache
            manifest = json.loads((self.adapter_path.parent / 'training_manifest.json').read_text(encoding='utf-8'))
            revision = manifest['resolved_base_revision']

            def cached(name):
                path = try_to_load_from_cache(settings.finetuned_base_model, name, revision=revision)
                return Path(path) if isinstance(path, str) and Path(path).is_file() else None

            if not cached('config.json') or not cached('tokenizer_config.json') or not cached('tokenizer.json'):
                return False
            if cached('model.safetensors'):
                return True
            index = cached('model.safetensors.index.json')
            if index:
                names = set(json.loads(index.read_text(encoding='utf-8'))['weight_map'].values())
                return bool(names) and all(cached(name) for name in names)
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return False

    @property
    def unavailable_reason(self) -> str | None:
        required = [self.adapter_path / 'adapter_config.json', self.adapter_path.parent / 'training_manifest.json']
        if not all(path.is_file() for path in required) or not any(
            (self.adapter_path / name).is_file() and (self.adapter_path / name).stat().st_size > 0
            for name in ('adapter_model.safetensors', 'adapter_model.bin')
        ):
            return 'Thiếu adapter LoRA hoặc training manifest. Xem hướng dẫn huấn luyện trong README.'
        try:
            manifest = json.loads(required[1].read_text(encoding='utf-8'))
            config = json.loads(required[0].read_text(encoding='utf-8'))
            if (not isinstance(manifest, dict) or not isinstance(config, dict)
                    or manifest.get('base_model') != settings.finetuned_base_model
                    or not manifest.get('resolved_base_revision')
                    or config.get('base_model_name_or_path') != settings.finetuned_base_model):
                return 'Metadata adapter không khớp model nền hoặc thiếu revision.'
        except (OSError, ValueError, TypeError):
            return 'Không đọc được metadata adapter LoRA.'
        if any(find_spec(name) is None for name in ('torch', 'transformers', 'peft')):
            return 'Thiếu thư viện inference. Cài torch và training/requirements.txt theo README.'
        return None

    def _load(self):
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            if not self.ready:
                raise FineTunedModelUnavailable(self.unavailable_reason)
            if not self.base_cached:
                raise FineTunedModelUnavailable('Chưa có đủ model nền trong cache local. Chạy python -m training.prepare_runtime trước khi dùng LoRA.')
            try:
                import torch
                from peft import PeftModel
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise FineTunedModelUnavailable(
                    'Thiếu gói transformers/peft/torch. Cài backend/training/requirements.txt theo TUTORIAL.md.'
                ) from exc
            torch.set_num_threads(settings.finetuned_cpu_threads)

            manifest_path = self.adapter_path.parent / 'training_manifest.json'
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            base_id = settings.finetuned_base_model
            if manifest.get('base_model') != base_id:
                raise FineTunedModelUnavailable('Base model không khớp training_manifest.json; kiểm tra FINETUNED_BASE_MODEL.')
            revision = manifest.get('resolved_base_revision')
            if not revision:
                raise FineTunedModelUnavailable('training_manifest.json thiếu resolved_base_revision; cần tạo adapter bằng pipeline của dự án.')
            self._tokenizer = AutoTokenizer.from_pretrained(base_id, revision=revision, local_files_only=True)
            base = AutoModelForCausalLM.from_pretrained(
                base_id,
                revision=revision,
                torch_dtype=torch.float32,
                low_cpu_mem_usage=True,
                local_files_only=True,
            )
            model = PeftModel.from_pretrained(base, str(self.adapter_path))
            device = self._resolve_device(torch)
            model.to(device)
            model.eval()
            self._device, self._model = device, model

    @staticmethod
    def _resolve_device(torch) -> str:
        requested = settings.finetuned_device
        if requested == 'auto':
            return 'cuda' if torch.cuda.is_available() else 'cpu'
        if requested == 'cuda' and not torch.cuda.is_available():
            raise FineTunedModelUnavailable('FINETUNED_DEVICE=cuda nhưng không thấy GPU CUDA.')
        return requested

    def _complete(self, messages: list[dict[str, str]], cancelled: threading.Event) -> str:
        if not self._generate_lock.acquire(blocking=False):
            raise FineTunedModelUnavailable('Mô hình đang xử lý một yêu cầu khác. Vui lòng thử lại sau.')
        try:
            return self._generate(messages, cancelled)
        finally:
            self._generate_lock.release()

    def _generate(self, messages: list[dict[str, str]], cancelled: threading.Event) -> str:
        self._load()
        import torch
        from transformers import StoppingCriteria, StoppingCriteriaList

        class Cancelled(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                return cancelled.is_set()

        if cancelled.is_set():
            return ''

        encoded = self._tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors='pt',
            return_dict=True,
        )
        input_ids = encoded['input_ids'].to(self._device)
        attention_mask = encoded['attention_mask'].to(self._device)
        if input_ids.shape[-1] > settings.finetuned_max_input_tokens:
            raise FineTunedModelUnavailable('Ngữ cảnh nguồn quá dài. Thu hẹp câu hỏi tới Điều/Khoản cụ thể; hệ thống không tự cắt mất điều kiện trong trích đoạn.')
        with torch.inference_mode():
            generated = self._model.generate(
                input_ids=input_ids,
                attention_mask=attention_mask,
                max_new_tokens=settings.finetuned_max_new_tokens,
                do_sample=False,
                repetition_penalty=1.05,
                pad_token_id=self._tokenizer.eos_token_id,
                eos_token_id=self._tokenizer.eos_token_id,
                stopping_criteria=StoppingCriteriaList([Cancelled()]),
            )
        return self._tokenizer.decode(generated[0, input_ids.shape[-1]:], skip_special_tokens=True).strip()

    async def complete(self, messages: list[dict[str, str]]) -> str:
        cancelled = threading.Event()
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._complete, messages, cancelled),
                timeout=settings.finetuned_timeout_seconds,
            )
        except TimeoutError as exc:
            raise FineTunedModelUnavailable('Mô hình xử lý quá thời gian cho phép. Thử câu hỏi ngắn hơn hoặc mở trích đoạn nguồn.') from exc
        finally:
            cancelled.set()


_default_generator = FineTunedGenerator()


def get_default_generator() -> FineTunedGenerator:
    return _default_generator
