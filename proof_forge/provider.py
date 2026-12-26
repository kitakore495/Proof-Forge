"""Optional single-shot proposal. No code execution or verification authority."""
import json
from urllib.request import Request, urlopen

from .synthesis import contract_only


def prompt(source, spec):
    return ("Give one inductive loop invariant and nonnegative strictly decreasing "
            "integer rank at guarded loop heads. Return only JSON like "
            '{"invariant":"x >= 0","rank":"x"}. Use Python expressions over loop-head '
            "variables and old_ arguments. Allow and/or/not, single comparisons, "
            "+, -, constant multiplication, // and % by positive literals. No calls.\n"
            + source + "\n" + contract_only(spec))


def request(message, key, *, temperature=0, timeout=60, opener=None):
    body = dict(model="deepseek-flash", messages=[dict(role="user", content=message)],
                response_format={"type": "json_object"}, max_tokens=1024,
                thinking={"type": "disabled"}, temperature=temperature)
    req = Request("https://api.deepseek.com/chat/completions", json.dumps(body).encode(),
                  {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with (opener or urlopen)(req, timeout=timeout) as response:
        data = json.load(response)
    return dict(model=data["model"], usage=data.get("usage"),
                content=data["choices"][0]["message"]["content"])


def configured_key():
    """Called only after --deepseek and local failure. Never log a key."""
    import os
    from pathlib import Path

    key = os.getenv("DEEPSEEK_API_KEY")
    if key or os.name != "nt" or not os.getenv("LOCALAPPDATA"):
        return key
    path = Path(os.environ["LOCALAPPDATA"]) / "ProofForge" / "providers.dpapi.json"
    if not path.is_file():
        return None
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    if config.get("DEEPSEEK_API_BASE") != "https://api.deepseek.com":
        raise ValueError("unsupported provider URL")
    return _windows_secret(bytes.fromhex(config["DEEPSEEK_API_KEY"]))


def _windows_secret(encrypted):
    """Read a current-user PowerShell ConvertFrom-SecureString DPAPI blob."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class Blob(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]

    buffer = ct.create_string_buffer(encrypted)
    source = Blob(len(encrypted), ct.cast(buffer, ct.c_void_p))
    output = Blob()
    unprotect = ct.windll.crypt32.CryptUnprotectData
    unprotect.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p,
                          ct.c_void_p, wt.DWORD, ct.POINTER(Blob)]
    unprotect.restype = wt.BOOL
    if not unprotect(ct.byref(source), None, None, None, None, 1, ct.byref(output)):
        raise OSError("cannot read local configuration")
    try:
        return ct.string_at(output.data, output.size).decode("utf-16-le")
    finally:
        ct.memset(output.data, 0, output.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(output.data))
