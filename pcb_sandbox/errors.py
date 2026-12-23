# -*- coding: utf-8 -*-
class SandboxError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint

    def to_dict(self):
        return {"ok": False, "error": {"code": self.code, "message": self.message, "hint": self.hint}}
