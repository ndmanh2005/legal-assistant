"""Download the exact base revision required by the trained adapter (about 1 GB)."""
import json
from pathlib import Path

from app.core.config import ROOT, settings


def main():
    from huggingface_hub import snapshot_download
    adapter = Path(settings.finetuned_adapter_path)
    if not adapter.is_absolute():
        adapter = ROOT / adapter
    manifest = json.loads((adapter.parent / 'training_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('base_model') != settings.finetuned_base_model or not manifest.get('resolved_base_revision'):
        raise SystemExit('Manifest does not match FINETUNED_BASE_MODEL or has no pinned revision.')
    try:
        location = snapshot_download(
            repo_id=manifest['base_model'], revision=manifest['resolved_base_revision'],
            allow_patterns=['*.json', '*.safetensors', 'merges.txt', 'vocab.json', '*.jinja'],
            max_workers=4,
        )
    except OSError as exc:
        if getattr(exc, 'winerror', None) != 1314:
            raise
        # Some Windows environments report symlink support but deny creating one.
        # Download into the same pinned snapshot using regular files, no elevation.
        location = download_without_symlinks(manifest)
    print(json.dumps({'base_model': manifest['base_model'], 'revision': manifest['resolved_base_revision'], 'cache': location}))


def download_without_symlinks(manifest):
    import httpx
    from huggingface_hub.constants import HF_HUB_CACHE
    model, revision = manifest['base_model'], manifest['resolved_base_revision']
    snapshot = Path(HF_HUB_CACHE) / ('models--' + model.replace('/', '--')) / 'snapshots' / revision
    snapshot.mkdir(parents=True, exist_ok=True)
    names = ('config.json', 'generation_config.json', 'tokenizer.json', 'tokenizer_config.json', 'merges.txt', 'vocab.json', 'model.safetensors')
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(90, connect=15)) as client:
        for name in names:
            target = snapshot / name
            if target.is_file() and target.stat().st_size:
                continue
            temporary = target.with_suffix(target.suffix + '.download')
            with client.stream('GET', f'https://huggingface.co/{model}/resolve/{revision}/{name}') as response:
                response.raise_for_status()
                size = 0
                with temporary.open('wb') as output:
                    for block in response.iter_bytes(1024 * 1024):
                        size += output.write(block)
                expected = response.headers.get('content-length')
                if not size or (expected and size != int(expected)):
                    raise RuntimeError(f'Incomplete model file: {name}. Rerun prepare_runtime.')
            temporary.replace(target)
            print(f'Downloaded {name}: {size} bytes', flush=True)
    return str(snapshot)


if __name__ == '__main__':
    main()
