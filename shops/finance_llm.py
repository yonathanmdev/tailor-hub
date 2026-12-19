"""Private, one-shot Qwen inference. The model never receives a queryset or a shop record."""
import json
import os
from pathlib import Path
import subprocess
import sys
from contextlib import nullcontext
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

income: money customers paid the shop, cash coming in, money in the till, takings, earnings. ገቢ, ብር ገባ, ስንት ሰራው, sint seraw
balance: unpaid amount, money still owed, ቀሪ ሂሳብ
debtors: WHO still owes money? names of debtors ማን አልከፈለም
deposit: up-front amounts, down payments, advances, ቀብድ, kebd
pickup: final payments received when customers collect their garments, ቀሪ ክፍያ ተከፈለ
sales: delivered sales, ሽያጭ
total: order value including unpaid amounts
average: average order value
missing: orders with no price set
count: number of orders
summary: overview of all finances
other: everything else including unsupported requests, costs, weather and unrelated topics

Examples:
How much did we make today? income
What's the amount of cash we took in yesterday? income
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
    folder = settings.FINANCE_AI_DIR
    if not folder or (settings.HOSTED_QWEN and not (folder / "enabled").is_file()):
        return False
    return all(path.is_file() for path in _paths())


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
        command = [
            str(executable), "-m", str(model), "-f", str(source), "--grammar", grammar,
            "--no-conversation", "--no-display-prompt", "--no-warmup", "--no-escape",
            "--offline", "--temp", "0", "-n", "16", "-c", "2048",
        ]
        slot = nullcontext()
        if settings.HOSTED_QWEN:
            from . import qwen_guard
            slot = qwen_guard.inference_slot(settings.FINANCE_AI_DIR)
            env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MALLOC_ARENA_MAX="2")
            command = [sys.executable, "-I", "-S", qwen_guard.__file__, *command,
                       "-t", "1", "-tb", "1", "-b", "64", "-ub", "64", "--no-repack", "--fit", "off"]
        else:
            command.extend(["-t", "4"])
        with slot as lock_fd:
            result = subprocess.run(
                command, pass_fds=() if lock_fd is None else (lock_fd,),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=16 if settings.HOSTED_QWEN else 20, cwd=executable.parent, env=env,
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
    basic = basic_intent(terms)
    if settings.HOSTED_QWEN and basic:
        return basic, period, False
    prediction = predict(question)
    # Cross-check against unambiguous wording, especially short transliterations
    # where a small model can confuse paid amounts, sales and deposits.
    if basic and basic != prediction:
        return basic, period, False
    if not prediction:
        raise unclear_question()
    if prediction == "balance" and terms.intersection({"who", "which", "ማን", "እነማን"}):
        prediction = "debtors"
    return prediction, period, True
