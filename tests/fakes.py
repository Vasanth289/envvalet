"""Fake secrets built at runtime, so no secret-shaped string appears in the source.

Keeps GitHub push protection and secret scanners from flagging this repo.
"""

import random
import string

_rng = random.Random(1234)
ALNUM = string.ascii_letters + string.digits


def rand(n: int, alphabet: str = ALNUM) -> str:
    return "".join(_rng.choice(alphabet) for _ in range(n))


def openai() -> str:
    return "sk-" + "proj-" + rand(48, ALNUM + "_-")


def anthropic() -> str:
    return "sk-" + "ant-" + "api03-" + rand(93, ALNUM + "_-") + "AA"


def aws_access_key() -> str:
    return "AK" + "IA" + rand(16, string.ascii_uppercase + "234567")


def github() -> str:
    return "gh" + "p_" + rand(36)


def stripe_live() -> str:
    return "sk" + "_live_" + rand(40)


def huggingface() -> str:
    return "h" + "f_" + rand(34)


def slack_webhook() -> str:
    return "https://hooks." + "slack.com/services/T" + rand(8) + "/B" + rand(10) + "/" + rand(24)


def random_secret(n: int = 40) -> str:
    return rand(n, ALNUM + "/+")


def private_key_block() -> str:
    body = "\n".join(rand(64, ALNUM + "+/") for _ in range(3))
    kind = "PRIVATE" + " KEY"
    return f"-----BEGIN {kind}-----\n{body}\n-----END {kind}-----"
