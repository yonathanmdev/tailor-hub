"""Private, one-shot Qwen inference. The model never receives a queryset or a shop record."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

from django.conf import settings

from .finance_assistant import basic_intent, question_parts, unclear_question


# Constrain the model to one topic. Dates and branch scope are resolved by the
# application so a predicted period cannot override a filter or invent a date.
REPORTS = {
    "income": "paid", "balance": "balance", "debtors": "debtors", "deposit": "deposits",
    "sales": "delivered", "total": "total", "average": "average", "missing": "unpriced",
    "count": "count", "summary": "summary",
    "pickup": "final_payments",
}
GRAMMAR = "root ::= " + " | ".join(json.dumps(word) for word in [*REPORTS, "other"])
SYSTEM = """Which topic best matches the shop owner's question? Understand English, Amharic and Romanized Amharic. Respond with just one keyword.

income: amount paid, money received, till intake, takings or earnings. ገቢ, ብር ገባ, ስንት ሰራው, sint seraw
balance: unpaid amount, money still owed, ቀሪ ሂሳብ
debtors: WHO still owes money? names of debtors ማን አልከፈለም
deposit: up-front amounts, down payments, advances, ቀብድ, kebd
pickup: final payments received when customers collect their garments, ቀሪ ክፍያ ተከፈለ
sales: delivered sales, ሽያጭ
total: total value of all orders
average: average order value
missing: orders with no price set
count: number of orders
summary: overview of all finances
other: everything else including unsupported requests, costs, weather and unrelated topics

Examples:
How much did we make today? income
ዛሬ ምን ያህል ሰራሁ? income
zare sint seraw? income
How much came in from deposits and final payments? income
What's still unpaid? balance
ደንበኞቼ ማን ማን ናቸው ያልከፈሉኝ? debtors
How much profit do we have? other"""

# Avoid launching several copies of the model on a small shop computer.
_inference = Lock()


def _paths():
    folder = settings.FINANCE_AI_DIR
    executable = "llama-completion.exe" if os.name == "nt" else "llama-completion"
    return folder / "bin" / executable, folder / "model.gguf"


def installed():
    return bool(settings.FINANCE_AI_DIR) and all(path.is_file() for path in _paths())


def _complete(question, system=SYSTEM, grammar=GRAMMAR):
    executable, model = _paths()
    # Qwen's non-thinking chat format. Keep user text out of process listings.
    content = json.dumps(question, ensure_ascii=False).replace("<", r"\u003c")
    prompt = (
        f"<|im_start|>system\n{system}<|im_end|>\n"
        f"<|im_start|>user\n{content}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    with TemporaryDirectory() as directory:
        source = Path(directory) / "prompt.txt"
        source.write_text(prompt, encoding="utf-8", newline="\n")
        env = {name: os.environ[name] for name in ("SystemRoot", "TEMP", "TMP") if name in os.environ}
        env["LD_LIBRARY_PATH"] = str(executable.parent)
        result = subprocess.run(
            [
                str(executable), "-m", str(model), "-f", str(source), "--grammar", grammar,
                "--no-conversation", "--no-display-prompt", "--no-warmup", "--no-escape",
                "--offline", "--temp", "0", "-n", "16", "-c", "2048", "-t", "4",
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=True, timeout=20, cwd=executable.parent, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    return result.stdout.decode("utf-8").strip().removesuffix(" [end of text]")


def predict(question, *, extra=None):
    """Return a validated prediction or None when local inference is unavailable."""
    if not installed() or not _inference.acquire(blocking=False):
        return None
    try:
        # Treat all unexpected output as unavailable, including numbers,
        # multiple topics or extra instructions.
        if extra:
            grammar = GRAMMAR + "".join(" | " + json.dumps(key) for key in extra)
            instructions = SYSTEM + "\nAdditional supported topics:\n" + "\n".join(
                f"{key}: {description}" for key, description in extra.items()
            )
            result = _complete(question, instructions, grammar)
            return result if result in extra else REPORTS.get(result)
        return REPORTS.get(_complete(question))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    finally:
        _inference.release()


def read_question(question):
    """Let free-form text reach Qwen without requiring a vocabulary match."""
    terms, period = question_parts(question)
    prediction = predict(question)
    # Cross-check against unambiguous wording, especially short transliterations
    # where a small model can confuse paid amounts, sales and deposits.
    basic = basic_intent(terms)
    if basic and basic != prediction:
        return basic, period, False
    if not prediction:
        raise unclear_question()
    if prediction == "balance" and terms.intersection({"who", "which", "ማን", "እነማን"}):
        prediction = "debtors"
    return prediction, period, True
