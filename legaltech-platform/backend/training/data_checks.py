"""Validate training inputs before allocating a model or starting optimization."""
import json
from app.core.answer_format import valid_answer, valid_refusal


def validate_splits(train, validation):
    if not train or not validation:
        raise ValueError('Both train and validation must contain records.')
    identifiers = set()
    groups = []
    for name, rows in (('train', train), ('validation', validation)):
        split_groups = set()
        for row in rows:
            for key in ('id', 'group_id', 'user_prompt', 'completion', 'kind'):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError(f'{name}: invalid field {key}')
            if row['id'] in identifiers:
                raise ValueError(f'Duplicate training/evaluation record: {row["id"]}')
            identifiers.add(row['id'])
            split_groups.add(row['group_id'])
            payload = json.loads(row['user_prompt'])
            if set(payload) != {'question', 'sources'} or not isinstance(payload['question'], str) or not isinstance(payload['sources'], list):
                raise ValueError(f'{row["id"]}: invalid RAG prompt payload')
            allowed = {source['citation'] for source in payload['sources']}
            if not (valid_answer(row['completion'], allowed) or valid_refusal(row['completion'])):
                raise ValueError(f'{row["id"]}: target answer fails current citation gate')
        groups.append(split_groups)
    if groups[0] & groups[1]:
        raise ValueError('Train/validation article groups overlap; evaluation would leak.')
    return {'train_groups': len(groups[0]), 'validation_groups': len(groups[1])}


def supervised_tokens(group):
    # The first token is ignored by shifted causal-LM loss.
    return sum(label != -100 for row in group for label in row['labels'][1:])


def accumulation_weights(groups, accumulation):
    """Weights that reproduce token-mean loss, including a short last window."""
    if accumulation < 1:
        raise ValueError('gradient_accumulation_steps must be positive')
    weights = []
    for start in range(0, len(groups), accumulation):
        counts = [supervised_tokens(group) for group in groups[start:start + accumulation]]
        total = sum(counts)
        if not total or any(count == 0 for count in counts):
            raise ValueError('A training batch has no supervised tokens')
        weights.extend(count / total for count in counts)
    return weights
