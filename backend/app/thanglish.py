import http.client
import json
import logging
import re
import unicodedata
from functools import lru_cache
from urllib.parse import urlsplit

from . import config
from .errors import ProcessingCancelled, ProcessingError
from .local_tools import indic_words

logger = logging.getLogger(__name__)
TAMIL = re.compile(r"[\u0b80-\u0bff]+")
VOWELS = dict(zip("அஆஇஈஉஊஎஏஐஒஓஔஃ", "a aa i ee u oo e e ai o o au h".split()))
SIGNS = dict(zip("ாிீுூெேைொோௌ", "aa i ee u oo e e ai o o au".split()))
BASE = dict(zip("கஙசஞடணதநபமயரலவழளறனஜஷஸஹஶ", "k ng s nj t n th n p m y r l v zh l r n j sh s h sh".split()))
VOICED = {"க": "g", "ட": "d", "த": "dh", "ப": "b"}
COMMON = {"நான்": "Na", "எனக்கு": "enaku", "இருக்கிறது": "iruku", "இருக்கு": "iruku", "இந்த": "intha",
          "அந்த": "antha", "ரொம்ப": "romba", "புடிச்சிருக்கு": "pudichiruku", "வருவேன்": "varuven",
          "க்கு": "ku", "கு": "ku", "பண்ணு": "pannu", "இன்னிக்கு": "iniki", "பாக்கலாம்": "pakalam",
          "மட்டும்": "mattum", "பாத்துட்டு": "paathuttu", "பார்த்துட்டு": "paathuttu", "பண்ணிட்டு": "pannittu",
          "பயங்கரமா": "bayangarama", "திடீர்": "thideer", "அவர்களே": "avargale", "உங்களுக்கு": "ungalukku",
          "தான்": "thaan", "பாருங்க": "paarunga", "பண்ணுங்க": "pannunga", "மறக்காம": "marakkaama",
          "உங்களுக்குதான்": "ungalukku thaan", "உங்களுக்குத்தான்": "ungalukku thaan",
          "எனக்குத்தான்": "enaku thaan", "ஃபேன்": "fan", "ஃபேன்ஸ்": "fans"}
VARIANTS = {"naan": "na", "enakku": "enaku", "irukkirathu": "iruku", "irukku": "iruku",
            "pudichirukku": "pudichiruku", "indha": "intha", "andha": "antha"}


@lru_cache(maxsize=8192)
def literal(word):
    text = unicodedata.normalize("NFC", word)
    output = ""
    for index, char in enumerate(text):
        following = text[index + 1:index + 2]
        if char in BASE:
            sound = BASE[char]
            if index and text[index-1] != "்" and following != "்":
                sound = VOICED.get(char, sound)
            if index >= 2 and text[index-1] == "்" and text[index-2] in "ஙஞணநமன":
                sound = VOICED.get(char, sound)
            if text[index:index+3] == "ங்க":
                sound = "n"
            output += sound + ("" if following == "்" else SIGNS.get(following, "a"))
        elif char.isnumeric():
            output += str(int(unicodedata.numeric(char)))
        elif char not in SIGNS and char != "்":
            output += VOWELS.get(char, "Rs" if char == "௹" else "")
    return output


def romanize(text, conversational=True, custom=None, predictions=None):
    def convert(match):
        word = match.group()
        value = (predictions or {}).get(word, "")
        if not re.fullmatch(r"[a-zA-Z]+", value):
            value = literal(word)
        if conversational:
            value = COMMON.get(word, VARIANTS.get(value.lower(), value))
        value = (custom or {}).get(word, value)
        before = text[match.start()-1] if match.start() else ""
        after = text[match.end():match.end()+1]
        return (" " if before.isascii() and before.isalpha() else "") + value + (" " if after.isascii() and after.isalpha() else "")
    return TAMIL.sub(convert, text)


def correct(text):
    url = urlsplit(config.AI_BASE_URL)
    if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or not config.AI_TEXT_MODEL:
        raise ValueError("A loopback HTTP text model is required")
    prompt = ("You are a Romanized Tamil-English transcription correction engine. Correct only obvious spelling and "
              "transliteration errors. Preserve every spoken word, original meaning, English words, slang, and sentence "
              "order. Do not translate, summarize, paraphrase, add or remove words. Return only the corrected transcription.")
    payload = {"model": config.AI_TEXT_MODEL, "temperature": 0, "max_tokens": 512,
               "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}]}
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=min(config.AI_TIMEOUT_SECONDS, 15))
    try:
        headers = {"Content-Type": "application/json"}
        if config.AI_API_KEY:
            headers["Authorization"] = "Bearer " + config.AI_API_KEY
        connection.request("POST", url.path + "/chat/completions", json.dumps(payload), headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(response.status)
        return json.loads(response.read(65536))["choices"][0]["message"]["content"].split()
    finally:
        connection.close()


def validated(tokens, proposed, editable):
    if len(tokens) != len(proposed):
        return tokens
    for original, change, allowed in zip(tokens, proposed, editable):
        if original == change:
            continue
        if not allowed or not re.fullmatch("[a-zA-Z]+", change):
            return tokens
        if VARIANTS.get(original.lower(), original.lower()) != VARIANTS.get(change.lower(), change.lower()):
            return tokens
    return proposed


def transform(captions, options, directory, cancel, use_indic=True):
    warnings = []
    custom = dict(pair.strip().split("=", 1) for pair in options.spellings.split(",") if pair.strip())
    words = {word for caption in captions for word in TAMIL.findall(caption["text"]) if not any(char.isnumeric() for char in word)}
    predictions = {}
    if words and use_indic and config.INDICXLIT_PYTHON:
        try:
            predictions = indic_words(words, directory, cancel)
            if not isinstance(predictions, dict) or not predictions:
                raise ValueError("No candidates")
        except ProcessingCancelled:
            raise
        except Exception:
            predictions = {}
            logger.exception("IndicXlit unavailable")
            warnings.append("IndicXlit unavailable; using rule-based spelling.")
    correction = options.correction
    for caption in captions:
        if cancel.is_set():
            raise ProcessingCancelled()
        caption["original_text"] = caption["text"]
        mapped, tokens, editable, separators = [], [], [], []
        cursor = 0
        previous = ""
        source_words = caption["words"] or [{"text": caption["text"]}]
        for index, word in enumerate(source_words):
            text = word["text"]
            found = caption["text"].find(text, cursor)
            boundary = bool(TAMIL.search(previous[-1:])) != bool(TAMIL.match(text))
            space = found != cursor or (boundary and previous[-1:].isalpha() and text[:1].isalpha())
            cursor = max(cursor, found + len(text))
            previous = text
            parts = romanize(text, options.conversational, custom, predictions).split()
            if (options.conversational and text in {"வெயிட்", "வெய்ட்"} and text not in custom
                    and index + 1 < len(source_words) and source_words[index + 1]["text"].startswith("பண்ண")):
                parts = ["wait"]
            for position, part in enumerate(parts):
                separators.append(" " if tokens and (position or space) else "")
                tokens.append(part)
                editable.append(bool(TAMIL.fullmatch(text)) and text not in custom)
                if caption["words"]:
                    start = min(caption["end"], max(caption["start"], word["start"]))
                    end = max(start, min(caption["end"], word["end"]))
                    step = (end - start) / len(parts)
                    mapped.append({**word, "original_text": text, "source_index": index,
                                   "original_start": word["start"], "original_end": word["end"],
                                   "estimated": len(parts) > 1, "text": part,
                                   "start": round(start + position * step, 3), "end": round(start + (position+1) * step, 3)})
        if correction and any(editable):
            try:
                tokens = validated(tokens, correct(" ".join(tokens)), editable)
            except Exception:
                logger.warning("Local correction unavailable", exc_info=True)
                warnings.append("Local correction unavailable; keeping Romanized text.")
                correction = False
        for word, token in zip(mapped, tokens):
            word["text"] = token
        caption["words"] = mapped
        caption["text"] = "".join(separator + token for separator, token in zip(separators, tokens))
        if any(char.isalpha() and "LATIN" not in unicodedata.name(char, "") for char in caption["text"]):
            raise ProcessingError("unexpected_script", "Whisper returned an unsupported script. Try Tamil decoding or mixed-script captions.")
    return warnings
