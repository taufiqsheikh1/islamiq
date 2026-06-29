"""core/chunker.py — split a Bengali script into small chunks for ElevenLabs v3 TTS.

ElevenLabs v3 has a hard 5,000-char request cap, but more importantly, audio quality
degrades and generations start truncating well before that — ElevenLabs support
recommends targeting ~20-30 seconds of audio per call (2-3 sentences). Bengali speech
runs roughly 12-17 characters/second, so a ~300-char target lands comfortably inside
that window with margin (~20-25s) before the instability seen at longer generations.

Splitting strategy: walk the script and cut at the Bangla sentence-ending punctuation
(।, ॥, and for good measure ? / !) closest to the target chunk size, rather than at a
hard character boundary — this keeps every chunk a clean set of whole sentences, which
both reads more naturally for TTS prosody and keeps SRT segments tidy.
"""
import re

# Bangla sentence-ending punctuation, same set tts.py already uses for SRT segment
# boundaries — keeping these aligned matters so chunk boundaries and subtitle
# boundaries agree.
SENTENCE_ENDERS = ("।", "॥", "?", "!")

# Matches a sentence: any text up to and including one of the enders (greedy over
# the enders themselves so "??" / "।।" don't get split mid-punctuation), or, if the
# script doesn't end with one, whatever's left over as a final partial sentence.
_SENTENCE_RE = re.compile(r".+?(?:[।॥?!]+|$)", re.DOTALL)


def split_sentences(text: str) -> list[str]:
    """Split text into a list of sentences, each retaining its trailing punctuation."""
    sentences = [s.strip() for s in _SENTENCE_RE.findall(text) if s.strip()]
    return sentences


def chunk_script(text: str, target_chars: int = 300, hard_max_chars: int = 480) -> list[str]:
    """
    Split a script into chunks of roughly `target_chars` characters, breaking only at
    sentence boundaries (Bangla ।/॥ or ?/!) — never mid-sentence.

    Greedy strategy: accumulate whole sentences into the current chunk until adding
    the next one would push the chunk past `target_chars`, then flush. A single
    sentence longer than `hard_max_chars` (rare, but possible with a run-on script)
    is flushed on its own rather than forced into an undersized neighbour, since
    ElevenLabs still has the hard 5,000-char ceiling and breaking mid-sentence
    would hurt prosody more than one slightly-long chunk.

    Returns a list of chunk strings, each one a whitespace-joined run of sentences.
    """
    text = text.strip()
    if not text:
        return []

    sentences = split_sentences(text)
    if not sentences:
        return []

    chunks = []
    cur: list[str] = []
    cur_len = 0

    for sent in sentences:
        sent_len = len(sent)

        # A single oversized sentence (rare — usually means the script is
        # missing punctuation rather than one genuinely huge sentence): flush
        # whatever's pending, then break this one up on whitespace instead of
        # sending it through whole, since a script with no । at all would
        # otherwise become one giant chunk and hit the same instability this
        # module exists to avoid.
        if sent_len > hard_max_chars:
            if cur:
                chunks.append(" ".join(cur))
                cur, cur_len = [], 0
            chunks.extend(_split_long_sentence(sent, target_chars))
            continue

        # Adding this sentence would overflow the target — flush first, *unless*
        # the chunk so far is still empty (so we always make progress).
        if cur and cur_len + 1 + sent_len > target_chars:
            chunks.append(" ".join(cur))
            cur, cur_len = [], 0

        cur.append(sent)
        cur_len += sent_len + (1 if len(cur) > 1 else 0)

    if cur:
        chunks.append(" ".join(cur))

    return chunks


def _split_long_sentence(sentence: str, target_chars: int) -> list[str]:
    """
    Fallback for a 'sentence' with no internal punctuation that's still longer
    than hard_max_chars — break it on whitespace into ~target_chars pieces so
    it never gets sent to ElevenLabs as one oversized request.
    """
    words = sentence.split()
    pieces = []
    cur: list[str] = []
    cur_len = 0

    for word in words:
        word_len = len(word)
        if cur and cur_len + 1 + word_len > target_chars:
            pieces.append(" ".join(cur))
            cur, cur_len = [], 0
        cur.append(word)
        cur_len += word_len + (1 if len(cur) > 1 else 0)

    if cur:
        pieces.append(" ".join(cur))

    return pieces
