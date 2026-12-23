"""Reproducible LoRA SFT for the Pháp Điển answer generator.

* Runs on CUDA (Colab/Kaggle T4, local NVIDIA) with fp16/bf16 autocast, or on CPU (slow).
* Loss is computed on the assistant answer only (prompt tokens masked with -100).
* Writes ``<output_dir>/adapter`` + ``training_manifest.json`` - the exact files the backend
  (``app/services/finetuned_generator.py``) requires before it enables chat.

Examples::

    python -m training.train_lora                                # GPU config (training/config.json)
    python -m training.train_lora --config training/config.cpu.json   # CPU-only machine
"""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from app.core.prompts import SYSTEM_PROMPT  # noqa: E402
from app.core.answer_format import CITATION_GATE_VERSION  # noqa: E402
from data.chunking import CHUNKING_VERSION  # noqa: E402
from training.data_checks import accumulation_weights, supervised_tokens, validate_splits  # noqa: E402


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def balanced_sample(rows: list[dict], limit: int, seed: int) -> list[dict]:
    """Seeded sample with answerability balance and round-robin document coverage."""
    if len(rows) <= limit:
        return list(rows)
    rng = random.Random(seed)
    buckets = {'grounded': [], 'abstain': [], 'abstain_out_of_corpus': []}
    for row in rows:
        kind = row.get('kind', 'grounded')
        key = 'grounded' if kind in ('grounded', 'curated') else kind
        buckets.setdefault(key, []).append(row)

    quotas = {'grounded': round(limit * 0.70), 'abstain': round(limit * 0.15)}
    quotas['abstain_out_of_corpus'] = limit - sum(quotas.values())
    selected: list[dict] = []
    for kind, quota in quotas.items():
        bucket = buckets.get(kind, [])
        if not bucket or quota <= 0:
            continue
        rng.shuffle(bucket)
        if kind == 'grounded':
            by_document: dict[str, list[dict]] = {}
            for row in bucket:
                number = (row.get('source') or {}).get('number') or row.get('source_number') or 'unknown'
                by_document.setdefault(number, []).append(row)
            docs = list(by_document)
            rng.shuffle(docs)
            target_grounded = min(quota, len(bucket))
            grounded_selected = 0
            while grounded_selected < target_grounded:
                added = False
                for doc in docs:
                    if by_document[doc]:
                        selected.append(by_document[doc].pop())
                        grounded_selected += 1
                        added = True
                        if grounded_selected >= target_grounded:
                            break
                if not added:
                    break
        else:
            selected.extend(bucket[:quota])

    if len(selected) < limit:
        selected_ids = {id(row) for row in selected}
        remaining = [row for row in rows if id(row) not in selected_ids]
        rng.shuffle(remaining)
        selected.extend(remaining[:limit - len(selected)])
    rng.shuffle(selected)
    return selected[:limit]


def pick_device(requested: str):
    import torch
    if requested == 'auto':
        requested = 'cuda' if torch.cuda.is_available() else 'cpu'
    if requested == 'cuda' and not torch.cuda.is_available():
        raise SystemExit('Requested --device cuda but no CUDA GPU is visible.')
    if requested == 'cuda':
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    else:
        dtype = None
    return requested, dtype


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=HERE / 'config.json')
    parser.add_argument('--data-dir', type=Path, default=HERE / 'data' / 'prepared')
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--overwrite-output', action='store_true', help='Explicitly permit replacing an existing adapter.')
    parser.add_argument('--device', choices=('auto', 'cuda', 'cpu'), default='auto')
    parser.add_argument('--allow-small-data', action='store_true', help='Allow an explicitly exploratory run below the minimum data threshold.')
    parser.add_argument('--threads', type=int, default=max(1, min(8, os.cpu_count() or 1)))
    parser.add_argument('--progress-every', type=int, default=25, help='Print and persist a record every N optimizer steps.')
    parser.add_argument('--max-steps', type=int, default=0, help='Stop after N optimizer steps (smoke tests only).')
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    for key in ('per_device_batch_size', 'gradient_accumulation_steps', 'epochs', 'max_length', 'min_train_examples'):
        if int(cfg.get(key, 0)) < 1:
            raise SystemExit(f'Configuration {key} must be positive.')
    if args.threads < 1 or args.max_steps < 0 or not math.isfinite(float(cfg['learning_rate'])) or float(cfg['learning_rate']) <= 0:
        raise SystemExit('Invalid threads, max-steps or learning rate.')
    out = args.output_dir or (HERE.parent / Path(cfg['output_dir']))
    if not args.overwrite_output and ((out / 'adapter/adapter_config.json').exists() or (out / 'training_manifest.json').exists()):
        raise SystemExit('Output contains an existing adapter. Choose a new --output-dir or explicitly pass --overwrite-output.')
    report_file = args.data_dir / 'dataset_report.json'
    report = json.loads(report_file.read_text(encoding='utf-8')) if report_file.is_file() else {}
    prompt_hash = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
    if (report.get('system_prompt_sha256') != prompt_hash or report.get('citation_gate_version') != CITATION_GATE_VERSION
            or report.get('chunking_version') != CHUNKING_VERSION):
        raise SystemExit('Prepared dataset is missing or stale for this prompt/citation gate. Run python -m training.prepare_sft first (use the same --output-dir as --data-dir).')
    train_rows = read_jsonl(args.data_dir / 'train.jsonl')
    valid_rows = read_jsonl(args.data_dir / 'validation.jsonl')
    for name in ('train', 'validation'):
        digest = hashlib.sha256((args.data_dir / f'{name}.jsonl').read_bytes()).hexdigest()
        if report.get(f'{name}_sha256') != digest:
            raise SystemExit(f'{name}.jsonl does not match dataset_report.json. Prepare the dataset again.')
    try:
        validate_splits(train_rows, valid_rows)
    except (ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f'Invalid prepared dataset: {exc}') from exc
    min_examples = int(cfg['min_train_examples'])
    if len(train_rows) < min_examples and not args.allow_small_data:
        raise SystemExit(
            f"STOP: train set has {len(train_rows)} rows; configured minimum is {min_examples}. "
            'Run `python -m training.prepare_sft` first or add reviewed QA. '
            'For a clearly labeled pipeline experiment only, pass --allow-small-data.'
        )
    if not train_rows or not valid_rows:
        raise SystemExit('Train and validation must both contain rows; refusing to train/evaluate on the same records.')

    started_at = datetime.now(timezone.utc)
    import torch
    import transformers
    import peft
    import accelerate
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, get_cosine_schedule_with_warmup

    torch.set_num_threads(args.threads)
    seed = int(cfg['seed'])
    random.seed(seed)
    torch.manual_seed(seed)
    device, amp_dtype = pick_device(args.device)

    base_id = cfg['base_model']
    revision = cfg.get('base_revision', 'main')
    tokenizer = AutoTokenizer.from_pretrained(base_id, revision=revision)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(base_id, revision=revision, torch_dtype=torch.float32, low_cpu_mem_usage=True)
    resolved_revision = getattr(model.config, '_commit_hash', None) or revision
    model.config.use_cache = False
    if cfg.get('gradient_checkpointing', True):
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
        model.enable_input_require_grads()
    lora = LoraConfig(
        r=int(cfg['lora_r']), lora_alpha=int(cfg['lora_alpha']), lora_dropout=float(cfg['lora_dropout']),
        target_modules=cfg['target_modules'], bias='none', task_type=TaskType.CAUSAL_LM,
    )
    model = get_peft_model(model, lora)
    model.to(device)
    model.print_trainable_parameters()

    max_length = int(cfg['max_length'])
    skipped_long: list[str] = []

    def encode(row: dict) -> dict | None:
        messages = [{'role': 'system', 'content': SYSTEM_PROMPT}, {'role': 'user', 'content': row['user_prompt']}]
        prompt = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)
        full = tokenizer.apply_chat_template(messages + [{'role': 'assistant', 'content': row['completion']}],
                                             tokenize=True, add_generation_prompt=False)
        if hasattr(prompt, 'input_ids'):  # newer tokenizers may return BatchEncoding
            prompt, full = prompt['input_ids'], full['input_ids']
        if len(full) > max_length:
            skipped_long.append(row['id'])
            return None
        if full[:len(prompt)] != list(prompt):
            raise SystemExit('Chat template prefix mismatch; cannot mask the prompt reliably.')
        labels = [-100] * len(prompt) + list(full[len(prompt):])
        if all(x == -100 for x in labels):
            return None
        return {'input_ids': list(full), 'labels': labels, 'id': row['id'], 'kind': row['kind'],
                'source': row.get('source', {})}

    train_limit = cfg.get('train_example_limit')
    validation_limit = cfg.get('validation_example_limit')
    train_candidates = train_rows
    validation_candidates = valid_rows
    if train_limit is not None and len(train_candidates) > int(train_limit) * 3:
        train_candidates = balanced_sample(train_candidates, int(train_limit) * 3, seed)
    if validation_limit is not None and len(validation_candidates) > int(validation_limit) * 3:
        validation_candidates = balanced_sample(validation_candidates, int(validation_limit) * 3, seed + 1)

    train_data = []
    for index, row in enumerate(train_candidates, 1):
        encoded = encode(row)
        if encoded is not None:
            train_data.append(encoded)
        if index % 25 == 0 or index == len(train_candidates):
            print(json.dumps({'type': 'prepare', 'split': 'train', 'processed': index,
                              'total': len(train_candidates)}, ensure_ascii=True), flush=True)
    valid_data = []
    for index, row in enumerate(validation_candidates, 1):
        encoded = encode(row)
        if encoded is not None:
            valid_data.append(encoded)
        if index % 25 == 0 or index == len(validation_candidates):
            print(json.dumps({'type': 'prepare', 'split': 'validation', 'processed': index,
                              'total': len(validation_candidates)}, ensure_ascii=True), flush=True)
    available_train_examples, available_validation_examples = len(train_data), len(valid_data)
    if train_limit is not None and len(train_data) > int(train_limit):
        train_data = balanced_sample(train_data, int(train_limit), seed)
    if validation_limit is not None and len(valid_data) > int(validation_limit):
        valid_data = balanced_sample(valid_data, int(validation_limit), seed + 1)
    if len(train_data) < min_examples and not args.allow_small_data:
        raise SystemExit(f'After max_length filtering only {len(train_data)} train examples remain (<{min_examples}); no training was performed.')
    if not train_data or not valid_data:
        raise SystemExit('Length filtering removed all train or validation rows; increase max_length and rerun.')
    print(json.dumps({'device': device, 'amp': str(amp_dtype), 'train_examples': len(train_data),
                      'validation_examples': len(valid_data), 'skipped_long': len(skipped_long)}), flush=True)

    batch_size = int(cfg.get('per_device_batch_size', 1))
    accumulation = int(cfg['gradient_accumulation_steps'])
    epochs = int(cfg['epochs'])

    def batches(data: list[dict], shuffle_seed: int | None) -> list[list[dict]]:
        # Group similar lengths to reduce padding, then shuffle batch order.
        order = sorted(range(len(data)), key=lambda i: len(data[i]['input_ids']))
        groups = [[data[i] for i in order[s:s + batch_size]] for s in range(0, len(order), batch_size)]
        if shuffle_seed is not None:
            random.Random(shuffle_seed).shuffle(groups)
        return groups

    def collate(group: list[dict]) -> dict:
        width = max(len(e['input_ids']) for e in group)
        pad = tokenizer.pad_token_id
        ids = [e['input_ids'] + [pad] * (width - len(e['input_ids'])) for e in group]
        labels = [e['labels'] + [-100] * (width - len(e['labels'])) for e in group]
        mask = [[1] * len(e['input_ids']) + [0] * (width - len(e['input_ids'])) for e in group]
        return {'input_ids': torch.tensor(ids, device=device), 'labels': torch.tensor(labels, device=device),
                'attention_mask': torch.tensor(mask, device=device)}

    def forward(batch):
        if amp_dtype is not None:
            with torch.autocast(device_type='cuda', dtype=amp_dtype):
                return model(**batch).loss
        return model(**batch).loss

    out.mkdir(parents=True, exist_ok=True)
    adapter_dir = out / 'adapter'
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    log_path = out / f'train-{run_id}.jsonl'
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total_params = sum(p.numel() for p in model.parameters())
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),
                                  lr=float(cfg['learning_rate']), weight_decay=float(cfg.get('weight_decay', 0.0)))
    micro_per_epoch = math.ceil(len(train_data) / batch_size)
    total_updates = math.ceil(micro_per_epoch / accumulation) * epochs
    if args.max_steps:
        total_updates = min(total_updates, args.max_steps)
    scheduler = get_cosine_schedule_with_warmup(optimizer, int(total_updates * float(cfg.get('warmup_ratio', 0.03))), total_updates)
    scaler = torch.amp.GradScaler('cuda') if amp_dtype == torch.float16 else None
    events = []

    def log(record: dict) -> None:
        with log_path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
        print(json.dumps(record, ensure_ascii=True), flush=True)

    def eval_loss() -> float:
        model.eval()
        total, n = 0.0, 0
        with torch.inference_mode():
            for group in batches(valid_data, None):
                count = supervised_tokens(group)
                total += float(forward(collate(group))) * count
                n += count
        model.train()
        return total / max(n, 1)

    started = time.time()
    update = 0
    best_val = float('inf')
    stop = False
    for epoch in range(epochs):
        model.train()
        optimizer.zero_grad(set_to_none=True)
        losses = []
        loss_weights = []
        groups = batches(train_data, seed + epoch)
        weights = accumulation_weights(groups, accumulation)
        for micro, group in enumerate(groups, 1):
            loss = forward(collate(group))
            if not torch.isfinite(loss):
                raise RuntimeError('Non-finite training loss; refusing to save this run.')
            losses.append(float(loss.detach()))
            loss_weights.append(supervised_tokens(group))
            scaled = loss * weights[micro - 1]
            (scaler.scale(scaled) if scaler else scaled).backward()
            if micro % accumulation == 0 or micro == len(groups):
                if scaler:
                    scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0, error_if_nonfinite=not bool(scaler))
                stepped = True
                if scaler:
                    previous_scale = scaler.get_scale()
                    scaler.step(optimizer)
                    scaler.update()
                    stepped = scaler.get_scale() >= previous_scale
                else:
                    optimizer.step()
                if stepped:
                    scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                if not stepped:
                    log({'type': 'amp_overflow', 'epoch': epoch + 1, 'micro_batch': micro, 'optimizer_update_skipped': True})
                    continue
                update += 1
                if args.progress_every > 0 and (update % args.progress_every == 0):
                    recent = losses[-accumulation * args.progress_every:]
                    log({'type': 'step', 'epoch': epoch + 1, 'update': update, 'total_updates': total_updates,
                         'loss': round(sum(recent) / len(recent), 4), 'lr': scheduler.get_last_lr()[0],
                         'elapsed_seconds': round(time.time() - started, 1)})
                if args.max_steps and update >= args.max_steps:
                    stop = True
                    break
        val = eval_loss()
        if not math.isfinite(val) or update == 0:
            raise RuntimeError('Validation loss is non-finite or no optimizer step succeeded; no adapter will be released.')
        record = {'type': 'epoch', 'epoch': epoch + 1, 'train_loss': sum(loss * count for loss, count in zip(losses, loss_weights)) / sum(loss_weights), 'validation_loss': val,
                  'train_examples': len(train_data), 'validation_examples': len(valid_data),
                  'elapsed_seconds': round(time.time() - started, 1)}
        events.append(record)
        log(record)
        if val < best_val:
            best_val = val
            model.save_pretrained(adapter_dir, safe_serialization=True)
            tokenizer.save_pretrained(adapter_dir)
            log({'type': 'checkpoint', 'epoch': epoch + 1, 'saved': str(adapter_dir), 'validation_loss': val})
        if stop:
            break

    dataset_hash = hashlib.sha256((args.data_dir / 'train.jsonl').read_bytes() + (args.data_dir / 'validation.jsonl').read_bytes()).hexdigest()
    report_path = args.data_dir / 'dataset_report.json'
    manifest = {
        'run_id': run_id,
        'status': 'completed_training_run' if not args.max_steps else 'smoke_test_run',
        'claim_scope': 'LoRA optimization completed; this does not establish legal correctness or deployment readiness.',
        'started_at_utc': started_at.isoformat(),
        'finished_at_utc': datetime.now(timezone.utc).isoformat(),
        'base_model': base_id,
        'resolved_base_revision': resolved_revision,
        'system_prompt_sha256': prompt_hash,
        'citation_gate_version': CITATION_GATE_VERSION,
        'chunking_version': CHUNKING_VERSION,
        'loss_normalization': 'mean over supervised answer tokens; exact token weighting within each gradient accumulation window',
        'method': f'LoRA (fp32 weights, {"autocast " + str(amp_dtype) if amp_dtype else "fp32"}) on {device}',
        'device': device,
        'gpu_name': torch.cuda.get_device_name(0) if device == 'cuda' else None,
        'config': cfg,
        'dataset_sha256': dataset_hash,
        'dataset_report': json.loads(report_path.read_text(encoding='utf-8')) if report_path.is_file() else None,
        'train_examples': len(train_data),
        'validation_examples': len(valid_data),
        'available_train_examples_after_length_filter': available_train_examples,
        'available_validation_examples_after_length_filter': available_validation_examples,
        'dataset_train_rows': len(train_rows),
        'dataset_validation_rows': len(valid_rows),
        'training_candidate_rows_before_length_filter': len(train_candidates),
        'validation_candidate_rows_before_length_filter': len(validation_candidates),
        'selected_train_example_ids': [row['id'] for row in train_data],
        'selected_validation_example_ids': [row['id'] for row in valid_data],
        'sampling_method': 'seeded stratified sample (70% grounded, 15% in-corpus abstention, 15% out-of-corpus; grounded examples round-robin by document), candidate pool up to 3x cap before tokenization' if train_limit is not None else 'all rows in deterministic split',
        'skipped_long_example_ids': skipped_long,
        'optimizer_updates': update,
        'best_validation_loss': best_val,
        'trainable_parameters': trainable_params,
        'total_parameters': total_params,
        'python': sys.version,
        'torch': torch.__version__,
        'transformers': transformers.__version__,
        'peft': peft.__version__,
        'accelerate': accelerate.__version__,
        'platform': platform.platform(),
        'logical_cpu_count': os.cpu_count(),
        'cuda_available': torch.cuda.is_available(),
        'small_data_override': args.allow_small_data and len(train_data) < min_examples,
        'epoch_metrics': events,
        'log_file': log_path.name,
    }
    (out / 'training_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': manifest['status'], 'adapter': str(adapter_dir.resolve()),
                      'manifest': str((out / 'training_manifest.json').resolve())}, ensure_ascii=True))


if __name__ == '__main__':
    main()
