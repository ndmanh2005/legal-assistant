"""Paired base-vs-LoRA evaluation.

Two test sets:
1. ``eval_cases.json`` - hand-authored questions (their source articles are forced into the
   validation split by prepare_sft, so they are never seen in training).
2. ``--validation-sample N`` - N rows drawn from ``data/prepared/validation.jsonl`` (held-out
   articles, same prompt format as runtime, with distractor passages and refusal cases).

Metrics are transparent lexical proxies (exact citation, verbatim quote, refusal, citation gate),
not an expert legal review.
"""
import argparse
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))
from data.chunking import legal_chunks  # noqa: E402
from app.core.prompts import SYSTEM_PROMPT  # noqa: E402
from data.chunking import CHUNKING_VERSION  # noqa: E402
from app.core.answer_format import CITATION_GATE_VERSION, build_user_message, is_refusal, repair_verbatim_citations, source_payload, valid_answer, valid_refusal  # noqa: E402
from training.prepare_sft import citation_for  # noqa: E402


def load_evidence(raw_dir: Path) -> dict[tuple[str, str, str, str], dict]:
    evidence = {}
    for path in sorted(raw_dir.glob('*.json')):
        doc = json.loads(path.read_text(encoding='utf-8-sig'))
        for chunk in legal_chunks(doc['content']):
            key = (doc['number'], chunk['article_number'], chunk['clause_number'], chunk['point'])
            evidence[key] = source_payload(citation_for(doc, chunk), chunk['content'], doc['effective_status'], doc.get('note', ''))
    return evidence


def load_model(base_id: str, revision: str, adapter: Path | None, device: str):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(base_id, revision=revision)
    dtype = torch.float16 if device == 'cuda' else torch.float32
    model = AutoModelForCausalLM.from_pretrained(base_id, revision=revision, torch_dtype=dtype, low_cpu_mem_usage=True)
    if adapter:
        if not (adapter / 'adapter_config.json').is_file():
            raise SystemExit(f'LoRA adapter does not exist: {adapter}; baseline may run, tuned evaluation must wait for training.')
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, str(adapter))
    model.to(device)
    model.eval()
    return tokenizer, model, torch


def complete(tokenizer, model, torch, user_message: str, max_new_tokens: int, device: str) -> str:
    encoded = tokenizer.apply_chat_template(
        [{'role': 'system', 'content': SYSTEM_PROMPT}, {'role': 'user', 'content': user_message}],
        tokenize=True, add_generation_prompt=True, return_tensors='pt', return_dict=True,
    )
    ids = encoded['input_ids'].to(device)
    mask = encoded['attention_mask'].to(device)
    with torch.inference_mode():
        generated = model.generate(input_ids=ids, attention_mask=mask, max_new_tokens=max_new_tokens, do_sample=False,
                                   repetition_penalty=1.05, eos_token_id=tokenizer.eos_token_id, pad_token_id=tokenizer.eos_token_id)
    return tokenizer.decode(generated[0, ids.shape[-1]:], skip_special_tokens=True).strip()


def score_case(answer: str, case: dict, sources: list[dict]) -> dict:
    allowed = {s['citation'] for s in sources}
    abstained = is_refusal(answer)
    gate = valid_answer(answer, allowed) or valid_refusal(answer)
    if case['answerable']:
        citation_ok = bool(case.get('expected_citation') and case['expected_citation'] in answer)
        hits = sum(1 for p in case['expected_phrases'] if p.casefold() in answer.casefold())
        recall = hits / len(case['expected_phrases']) if case['expected_phrases'] else None
        correct = hits == len(case['expected_phrases']) and citation_ok and not abstained
        return {'correct': correct, 'abstained': abstained, 'citation_exact_match': citation_ok,
                'expected_phrase_recall': recall, 'citation_gate_pass': gate}
    return {'correct': abstained and gate, 'abstained': abstained, 'citation_exact_match': None,
            'expected_phrase_recall': None, 'citation_gate_pass': gate}


def summarize(rows: list[dict]) -> dict:
    ans = [r for r in rows if r['answerable']]
    una = [r for r in rows if not r['answerable']]
    mean = lambda xs: (sum(xs) / len(xs)) if xs else None  # noqa: E731
    return {
        'n': len(rows), 'n_answerable': len(ans), 'n_unanswerable': len(una),
        'exact_supported_answer_accuracy': mean([r['correct'] for r in ans]),
        'citation_exact_match_rate': mean([r['citation_exact_match'] for r in ans]),
        'mean_expected_phrase_recall': mean([r['expected_phrase_recall'] for r in ans if r['expected_phrase_recall'] is not None]),
        'false_refusal_rate': mean([r['abstained'] for r in ans]),
        'abstention_accuracy': mean([r['correct'] for r in una]),
        'citation_gate_pass_rate': mean([r['citation_gate_pass'] for r in rows]),
    }


def validation_cases(path: Path, n: int, seed: int) -> list[dict]:
    rows = [json.loads(l) for l in path.read_text(encoding='utf-8').splitlines() if l.strip()]
    rows = random.Random(seed).sample(rows, min(n, len(rows)))
    cases = []
    for r in rows:
        payload = json.loads(r['user_prompt'])
        answerable = r['kind'] in ('grounded', 'curated')
        gold = r['source'].get('citation') if answerable else None
        gold_text = next((s['text'] for s in payload['sources'] if s['citation'] == gold), '') if gold else ''
        # Expected phrase: the passage's own last line (the rule itself), which must be quoted verbatim.
        phrase = gold_text.strip().split('\n')[-1][:120] if gold_text else ''
        cases.append({'id': r['id'], 'question': payload['question'], 'answerable': answerable,
                      'sources': payload['sources'], 'expected_citation': gold,
                      'expected_phrases': [phrase] if phrase else []})
    return cases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=HERE / 'config.json')
    parser.add_argument('--cases', type=Path, default=HERE / 'data' / 'eval_cases.json')
    parser.add_argument('--raw-dir', type=Path, default=BACKEND / 'data' / 'raw')
    parser.add_argument('--data-dir', type=Path, default=HERE / 'data' / 'prepared')
    parser.add_argument('--adapter', type=Path, default=BACKEND / 'artifacts' / 'legal-lora' / 'adapter')
    parser.add_argument('--mode', choices=('base', 'finetuned', 'both'), default='both')
    parser.add_argument('--validation-sample', type=int, default=0, help='Also score N held-out rows from validation.jsonl')
    parser.add_argument('--output-dir', type=Path, default=HERE / 'evaluation' / 'results')
    parser.add_argument('--device', choices=('auto', 'cuda', 'cpu'), default='auto')
    parser.add_argument('--threads', type=int, default=4)
    # Keep paired evaluation aligned with app.core.config.finetuned_max_new_tokens.
    parser.add_argument('--max-new-tokens', type=int, default=1024)
    parser.add_argument('--seed', type=int, default=123)
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    manifest_path = args.adapter.parent / 'training_manifest.json'
    training_manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
    revision = training_manifest.get('resolved_base_revision', cfg.get('base_revision', 'main'))
    evidence = load_evidence(args.raw_dir)

    suites: dict[str, list[dict]] = {}
    hand = []
    for case in json.loads(args.cases.read_text(encoding='utf-8'))['cases']:
        sources = []
        if case['answerable']:
            ref = (case['source_number'], case['source_article'], case.get('source_clause') or '', case.get('source_point') or '')
            if ref not in evidence:
                raise SystemExit(f"Evaluation source reference not found in raw corpus: {case['id']} -> {ref}")
            sources = [evidence[ref]]
        hand.append({**case, 'sources': sources})
    suites['eval_cases'] = hand
    if args.validation_sample:
        suites['validation_sample'] = validation_cases(args.data_dir / 'validation.jsonl', args.validation_sample, args.seed)

    import torch
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if args.device == 'auto' else args.device
    torch.set_num_threads(args.threads)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {}
    modes = ['base', 'finetuned_lora'] if args.mode == 'both' else (['base'] if args.mode == 'base' else ['finetuned_lora'])
    resolved_revision = revision
    for mode in modes:
        tokenizer, model, torch = load_model(cfg['base_model'], revision, args.adapter if mode == 'finetuned_lora' else None, device)
        resolved_revision = getattr(model.config, '_commit_hash', None) or revision
        outputs[mode] = {}
        for suite, cases in suites.items():
            rows = []
            for i, case in enumerate(cases, 1):
                raw_answer = complete(tokenizer, model, torch, build_user_message(case['question'], case['sources']), args.max_new_tokens, device)
                answer, repaired = repair_verbatim_citations(raw_answer, case['sources'])
                rows.append({'case_id': case['id'], 'answerable': case['answerable'], **score_case(answer, case, case['sources']), 'answer': answer, 'raw_answer': raw_answer, 'verbatim_citations_added': repaired})
                print(json.dumps({'mode': mode, 'suite': suite, 'case': i, 'total': len(cases), 'correct': rows[-1]['correct']}), flush=True)
            outputs[mode][suite] = {'metrics': summarize(rows), 'cases': rows}
        del model, tokenizer
        if device == 'cuda':
            torch.cuda.empty_cache()

    now = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    report = {
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'base_model': cfg['base_model'],
        'base_revision_resolved': resolved_revision,
        'adapter': str(args.adapter.resolve()),
        'device': device,
        'generation': {'max_new_tokens': args.max_new_tokens, 'do_sample': False},
        'citation_gate_version': CITATION_GATE_VERSION,
        'chunking_version': CHUNKING_VERSION,
        'system_prompt_sha256': hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        'training_manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest() if manifest_path.is_file() else None,
        'postprocessing': 'Append citations only to otherwise uncited paragraphs quoting an entire supplied passage (optionally without the article heading); same rule for both models.',
        'eval_file_sha256': hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        'method': 'same questions and same source passages given to base and LoRA; isolates generation, not retrieval',
        'limitations': [
            'Small corpus (8 documents); eval_cases is a short hand-written list, validation_sample uses templated questions.',
            'Phrase match / exact citation / citation gate are lexical proxies, not expert legal correctness review.',
            'Held-out articles come from the same documents; this is not out-of-domain generalization.',
            'The no-source case directly probes model abstention; the app itself returns a fixed refusal before model invocation when retrieval returns no hits.',
        ],
        'training_manifest': manifest_path.name if training_manifest else None,
        'results': outputs,
    }
    target = args.output_dir / f'evaluation-{now}.json'
    text = json.dumps(report, ensure_ascii=False, indent=2)
    target.write_text(text, encoding='utf-8')
    (args.output_dir / 'latest.json').write_text(text, encoding='utf-8')
    print(json.dumps({'status': 'completed', 'report': str(target.resolve()),
                      'metrics': {m: {s: v['metrics'] for s, v in suites_.items()} for m, suites_ in outputs.items()}},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
