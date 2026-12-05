"""Small, deterministic reference checker using only the standard library."""

import argparse
import json
from pathlib import Path
import re
import sys


# These thresholds, qualifiers, and word mappings are heuristics, not entailment.
SUPPORTED_THRESHOLD = 0.85
PARTIAL_THRESHOLD = 0.50
ADJACENT_MIN_GAIN = 0.10
QUALIFIER_PHRASES = ("limited", "from the date of purchase", "original proof of purchase")
NEGATION_WORDS = frozenset("not no never without cannot".split())
STOP_WORDS = frozenset(
    "a an the all is are be been was were of from with to in on only "
    "do does did have has that which it such as and but whereas".split()
) | NEGATION_WORDS
NUMBER_WORDS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve".split(),
    map(str, range(13)),
))
UNITS = ("year", "month", "week", "day", "hour", "minute", "second", "dollar", "percent")
WORD_FORMS = {
    "laptops": "laptop", "includes": "include", "come": "include",
    "covers": "cover", "covered": "cover", "defects": "defect",
    "repairs": "repair", "requires": "require", "required": "require",
    **{unit + "s": unit for unit in UNITS},
    **NUMBER_WORDS,
}


def _sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text.strip())
            if part.strip()]


def _normalize_word(word):
    if word in WORD_FORMS or word in STOP_WORDS:
        return WORD_FORMS.get(word, word)
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _words(text):
    text = text.lower().replace("\u2019", "'")
    text = text.replace("can't", "cannot").replace("won't", "will not")
    text = re.sub(r"n't\b", " not", text)
    return [_normalize_word(word)
            for word in re.findall(r"\d+(?:\.\d+)?|[a-z]+", text)]


def _tokens(text):
    return set(_words(text)) - STOP_WORDS


def _coverage(claim, evidence):
    tokens = _tokens(claim)
    overlap = len(tokens & _tokens(evidence))
    return overlap / max(len(tokens), 1)


def _match_rank(claim, evidence):
    # Prefer the tighter evidence when claim coverage is tied.
    precision = len(_tokens(claim) & _tokens(evidence)) / max(len(_tokens(evidence)), 1)
    return _coverage(claim, evidence), precision


def _negated(text):
    words = " ".join(_words(text)).replace("not only", "only").split()
    return bool(set(words) & NEGATION_WORDS)


def _quantities(text):
    words = " ".join(_words(text))
    return set(re.findall(r"\b(\d+(?:\.\d+)?) (" + "|".join(UNITS) + r")\b", words))


def _missing_qualifiers(claim, evidence):
    claim_words = " " + " ".join(_words(claim)) + " "
    evidence_words = " " + " ".join(_words(evidence)) + " "
    return [phrase for phrase in QUALIFIER_PHRASES
            if " " + " ".join(_words(phrase)) + " " in evidence_words
            and " " + " ".join(_words(phrase)) + " " not in claim_words]


def _clauses(text):
    # Deliberately limited scope handling; this is not a grammar parser.
    return [part.strip() for sentence in _sentences(text)
            for part in re.split(r";|\b(?:but|whereas)\b", sentence, flags=re.IGNORECASE)
            if part.strip()]


def _fact_rank(claim, evidence):
    # Match the subject/action before quantities, avoiding evidence from another fact.
    quantity_words = set(UNITS) | set(re.findall(r"\d+(?:\.\d+)?", claim + " " + evidence))
    quantity_words |= set(NUMBER_WORDS.values())
    anchors = _tokens(claim) - quantity_words
    return len(anchors & _tokens(evidence)) / max(len(anchors), 1), _match_rank(claim, evidence)


def _detail_conflict(claim, evidence):
    reference_clauses = _clauses(evidence)
    for clause in _clauses(claim):
        matched = max(reference_clauses, key=lambda part: _fact_rank(clause, part), default="")
        if _coverage(clause, matched) < PARTIAL_THRESHOLD:
            continue
        if _negated(clause) != _negated(matched):
            return "Negation conflicts with the matched reference."
        quantities = _quantities(clause)
        if quantities and not quantities <= _quantities(matched):
            return "A number/unit pair is absent or different in the matched reference fact."
    return None


def _judge(claim, evidence):
    coverage = _coverage(claim, evidence)
    if coverage < PARTIAL_THRESHOLD:
        return "NOT_SUPPORTED", "Insufficient matching evidence."
    conflict = _detail_conflict(claim, evidence)
    if conflict:
        return "NOT_SUPPORTED", conflict
    missing = _missing_qualifiers(claim, evidence)
    if coverage >= SUPPORTED_THRESHOLD and not missing:
        return "SUPPORTED", "Strong word overlap with matching polarity and quantities."
    if missing:
        return "PARTIAL", "Missing qualifier(s): " + ", ".join(missing)
    return "PARTIAL", "Only some claim details match the reference."


def check(reference, answer):
    """Return heuristic verdicts per answer sentence using one or two reference sentences.

    This approximates claims with sentences; it does not establish semantic entailment.
    """
    evidence_sentences = _sentences(reference)
    results = []
    for claim in _sentences(answer):
        candidates = list(evidence_sentences)
        for left, right in zip(evidence_sentences, evidence_sentences[1:]):
            pair = left + " " + right
            best_single = max(_coverage(claim, left), _coverage(claim, right))
            if _coverage(claim, pair) >= best_single + ADJACENT_MIN_GAIN:
                candidates.append(pair)
        evidence = max(candidates,
                       key=lambda sentence: _match_rank(claim, sentence),
                       default="")
        verdict, reason = _judge(claim, evidence)
        results.append(dict(claim=claim, verdict=verdict, evidence=evidence, reason=reason))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path, help="UTF-8 reference text file")
    parser.add_argument("--answer", required=True, type=Path, help="UTF-8 answer text file")
    args = parser.parse_args(argv)
    try:
        reference = args.reference.read_text(encoding="utf-8-sig")
        answer = args.answer.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    json.dump(check(reference, answer), sys.stdout, indent=2, ensure_ascii=True)
    print()


if __name__ == "__main__":
    main()
