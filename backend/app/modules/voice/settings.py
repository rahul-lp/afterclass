from dataclasses import dataclass, field
from os import environ


@dataclass(frozen=True)
class VoiceSettings:
    pipeline: str = "off"
    openai_key: str = field(default="", repr=False)
    reasoning_model: str = "gpt-6-luna"
    visual_model: str = ""
    live_model: str = "gpt-live-1.1"
    live_voice: str = ""
    inspect: bool = False
    practice_source_limit: int = 60
    luna_chaining: bool = False

    @classmethod
    def from_env(cls):
        source_limit = environ.get("VOICE_PRACTICE_SOURCE_LIMIT", "60").strip()
        return cls(
            pipeline=environ.get("VOICE_PIPELINE", "off").lower(),
            openai_key=environ.get("OPENAI_API_KEY", ""),
            reasoning_model=environ.get("REASONING_MODEL", "gpt-6-luna"),
            visual_model=environ.get("VISUAL_MODEL", ""),
            live_model=environ.get("OPENAI_REALTIME_MODEL", "gpt-live-1.1"),
            live_voice=environ.get("OPENAI_REALTIME_VOICE", ""),
            inspect=environ.get("APP_ENV") == "development" and environ.get("VOICE_INSPECT") == "1",
            luna_chaining=environ.get("APP_ENV") == "development" and environ.get("VOICE_LUNA_CHAINING") == "1",
            practice_source_limit=min(60, max(1, int(source_limit))) if source_limit.isascii()
            and source_limit.isdecimal() and len(source_limit) <= 2 else 60,
        )

    @property
    def unavailable(self):
        if self.pipeline != "b3":
            return "Voice is disabled. Set VOICE_PIPELINE to b3."
        if not self.openai_key:
            return "Set OPENAI_API_KEY to enable voice."
        return None
