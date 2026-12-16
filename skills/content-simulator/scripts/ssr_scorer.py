"""Offline Semantic Similarity Rating following Maier et al. (arXiv:2510.08338)."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
from statistics import fmean

# Five ordered reference sets spanning purchase and other next-step decisions.
ANCHORS = (
    ("I'll pass on this.", "I doubt I'd take the next step.", "I haven't decided yet.",
     "I might take the next step soon.", "I'm ready to take the next step now."),
    ("I would never buy this.", "I probably wouldn't buy this.", "I could go either way.",
     "I would probably buy this.", "I would definitely buy this."),
    ("I'm deleting this and moving on.", "I don't see myself following up.",
     "I'd need more information to decide.", "I'm leaning toward following up.",
     "I'll reach out to get started today."),
    ("This is a hard no for me.", "There's little chance I'd proceed.", "I'm on the fence.",
     "There's a good chance I'd proceed.", "I'm going ahead with it."),
    ("I have zero interest in this.", "I'm inclined to skip it.", "It depends on what else is available.",
     "This is worth trying.", "I'll sign up right away."),
)
NO_INTENT_TEXT = {"ok", "okay", "sure", "fine", "thanks", "thank you", "n a", "no comment"}


def summarize_pmf(pmf):
    expected = sum(rating * mass for rating, mass in enumerate(pmf, 1))
    return {
        "pmf": pmf,
        "expected_rating": expected,
        "entropy_bits": -sum(mass * math.log2(mass) for mass in pmf if mass),
        "variance": sum(mass * (rating - expected) ** 2 for rating, mass in enumerate(pmf, 1)),
    }


def _unit(vector):
    values = tuple(float(value) for value in vector)
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError("SSR vectors must contain finite numbers.")
    scale = max(map(abs, values))
    scaled = tuple(value / scale for value in values) if scale else values
    norm = math.hypot(*scaled) or 1.0
    return tuple(value / norm for value in scaled)


def score_vectors(response, anchor_sets):
    """Score a response vector against ordered rating anchors using shifted cosine."""
    vector = _unit(response)
    distributions = []
    for anchors in anchor_sets:
        if len(anchors) != 5:
            raise ValueError("Each SSR anchor set needs five vectors in rating order.")
        unit_anchors = [_unit(anchor) for anchor in anchors]
        if any(len(anchor) != len(vector) for anchor in unit_anchors):
            raise ValueError("SSR response and anchor vectors must have the same dimensions.")
        similarities = [sum(a * b for a, b in zip(vector, anchor)) for anchor in unit_anchors]
        lowest = min(similarities)
        shifted = [similarity - lowest for similarity in similarities]
        total = sum(shifted)
        if total > 1e-12:
            distributions.append([mass / total for mass in shifted])
    if len(anchor_sets) == 0:
        raise ValueError("SSR requires at least one anchor set.")
    if not distributions:
        return {"status": "unscored", "reason": "no_similarity_signal"}
    return {"status": "scored", **summarize_pmf([fmean(masses) for masses in zip(*distributions)])}


def _trigrams(text):
    normalized = " " + " ".join(re.findall(r"\w+", text.casefold())) + " "
    return Counter(normalized[index:index + 3] for index in range(len(normalized) - 2))


def score_texts(texts, backend="lexical", *, opening_verdict=False, model_path=None):
    texts = [re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0] if opening_verdict else text
             for text in texts]
    references = [anchor for group in ANCHORS for anchor in group]
    results = [{"status": "unscored", "reason": "no_intent_text"} for _ in texts]
    informative = []
    for index, text in enumerate(texts):
        normalized = " ".join(re.findall(r"[^\W\d_]+", text.casefold()))
        if normalized and normalized not in NO_INTENT_TEXT:
            informative.append((index, text))
    if backend == "lexical":
        terms = {term for reference in references for term in _trigrams(reference)}
        for index, text in informative:
            matches = terms.intersection(_trigrams(text))
            results[index] = (
                {"status": "non_diagnostic_smoke", "matched_trigrams": len(matches)}
                if matches else {"status": "unscored", "reason": "no_trigram_overlap"}
            )
    elif backend == "local-dense":
        if not informative:
            return results
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ValueError("Install sentence-transformers and NumPy to use local-dense.") from exc
        model_path = model_path or "sentence-transformers/all-MiniLM-L6-v2"
        try:
            model = SentenceTransformer(str(model_path), local_files_only=True, trust_remote_code=False)
            vectors = model.encode(references + [text for _, text in informative], convert_to_numpy=True)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError("Load a previously provisioned local all-MiniLM-L6-v2 model with --model-path.") from exc
        anchors = [vectors[index:index + 5] for index in range(0, len(references), 5)]
        for (index, _), vector in zip(informative, vectors[len(references):]):
            results[index] = score_vectors(vector, anchors)
    else:
        raise ValueError("Text SSR backend must be lexical or local-dense.")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("lexical", "local-dense", "vectors"), default="lexical")
    parser.add_argument("--text", help="Free-text reaction to score.")
    parser.add_argument("--vectors", type=Path, help="JSON with response and anchor_sets arrays.")
    parser.add_argument("--opening-verdict", action="store_true", help="Score only the opening sentence.")
    parser.add_argument("--model-path", type=Path, help="Previously provisioned local dense model directory.")
    args = parser.parse_args()
    try:
        if args.backend == "vectors" and args.vectors and args.text is None:
            data = json.loads(args.vectors.read_text(encoding="utf-8"))
            result = score_vectors(data["response"], data["anchor_sets"])
        elif args.backend != "vectors" and args.text and args.vectors is None:
            result = score_texts([args.text], args.backend, opening_verdict=args.opening_verdict,
                                 model_path=args.model_path)[0]
        else:
            raise ValueError("Provide --vectors for the vectors backend or --text for a text backend.")
        print(json.dumps(result, allow_nan=False))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
