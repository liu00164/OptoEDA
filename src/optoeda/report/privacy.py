"""工作台外发前的附加检查。原始对话不进入可分享文件。"""

import re

from optoeda.agent.record import scrub

_LOCAL = re.compile(
    r"""(?:\\\\|//[^/]+/|/(?:Users|home|mnt|tmp|etc|root|var|private|opt)/|\.\.[\\/]|"""
    r"""(?:api[_ -]?key|access[_ -]?token|token|secret|password|密码|密钥)["']?\s*[=：:])""",
    re.I,
)
_SENSITIVE = {
    "apikey", "accesstoken", "password", "secret", "email", "token", "account", "user",
    "modeltext", "answer", "text", "purpose", "project", "preview", "threadid",
    "sessionid", "uuid", "projectid", "sheetid", "pageid", "path",
}


def clean(value):
    return "[已隐藏]" if _LOCAL.search(value) else scrub(value)


def shareable(key):
    return clean(key) == key and re.sub(r"[-_ ]", "", key.lower()) not in _SENSITIVE
