"""Explicit, bounded CPU inference settings shared by launcher and adapter."""
import os

DEFAULT_MODEL = "qwen3:4b-instruct-2507-q4_K_M"


def integer(name, default, low, high):
    value = int(os.environ.get(name, default))
    if not low <= value <= high:
        raise ValueError("%s must be between %s and %s" % (name, low, high))
    return value


def options():
    return {"num_ctx": integer("CHAT_CONTEXT", 4096, 2048, 8192),
            "num_predict": integer("CHAT_MAX_TOKENS", 384, 128, 1024),
            "num_thread": integer("CHAT_THREADS", 4, 1, 6),
            "num_batch": integer("CHAT_BATCH", 128, 32, 256),
            "num_gpu": 0, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "seed": 42}


def reply_timeout():
    return integer("CHAT_REPLY_TIMEOUT", 300, 1, 300)
