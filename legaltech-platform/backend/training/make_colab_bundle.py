"""Pack only what training needs into ``training/colab_bundle.zip`` (a few hundred KB).

Upload that zip to the Colab/Kaggle notebook ``training/colab_train_lora.ipynb``.

    python -m training.make_colab_bundle
"""
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
INCLUDE = [
    'app/core/prompts.py',
    'app/core/answer_format.py',
    'data/chunking.py',
    'data/raw/*.json',
    'training/__init__.py',
    'training/prepare_sft.py',
    'training/train_lora.py',
    'training/data_checks.py',
    'training/evaluate.py',
    'training/config.json',
    'training/config.cpu.json',
    'training/config.cpu.balanced.json',
    'training/requirements.txt',
    'training/data/eval_cases.json',
    'training/data/curated_qa.jsonl',
    'training/data/curated_qa.template.jsonl',
]


def main() -> None:
    target = BACKEND / 'training' / 'colab_bundle.zip'
    files = []
    for pattern in INCLUDE:
        files += [p for p in BACKEND.glob(pattern) if p.is_file()]
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(set(files)):
            zf.write(path, Path('backend') / path.relative_to(BACKEND))
    print(f'Wrote {target} ({target.stat().st_size // 1024} KB, {len(set(files))} files)')


if __name__ == '__main__':
    main()
