from dataclasses import dataclass, field
from os import environ


@dataclass(frozen=True)
class VoiceSettings:
    pipeline: str = "off"
    openai_key: str = field(default="", repr=False)
    sarvam_key: str = field(default="", repr=False)
    reasoning_model: str = "gpt-6-luna"
    visual_model: str = ""
    live_model: str = "gpt-live-1.1"
    live_voice: str = ""
    stt_model: str = "saaras:v4"
    tts_model: str = "bulbul:v4-flash"
    tts_voice: str = "simran_enhi_customer"
    inspect: bool = False
    practice_source_limit: int = 60

    @classmethod
    def from_env(cls):
        source_limit = environ.get("VOICE_PRACTICE_SOURCE_LIMIT", "60").strip()
        return cls(
            pipeline=environ.get("VOICE_PIPELINE", "off").lower(),
            openai_key=environ.get("OPENAI_API_KEY", ""), sarvam_key=environ.get("SARVAM_API_KEY", ""),
            reasoning_model=environ.get("REASONING_MODEL", "gpt-6-luna"),
            visual_model=environ.get("VISUAL_MODEL", ""),
            live_model=environ.get("OPENAI_REALTIME_MODEL", "gpt-live-1.1"),
            live_voice=environ.get("OPENAI_REALTIME_VOICE", ""),
            stt_model=environ.get("SARVAM_STT_MODEL", "saaras:v4"),
            tts_model=environ.get("SARVAM_TTS_MODEL", "bulbul:v4-flash"),
            tts_voice=environ.get("SARVAM_TTS_VOICE", "simran_enhi_customer"),
            inspect=environ.get("APP_ENV") == "development" and environ.get("VOICE_INSPECT") == "1",
            practice_source_limit=min(60, max(1, int(source_limit))) if source_limit.isascii()
            and source_limit.isdecimal() and len(source_limit) <= 2 else 60,
        )

    @property
    def unavailable(self):
        if self.pipeline not in {"b3", "b4"}:
            return "Voice is disabled. Set VOICE_PIPELINE to b3 or b4."
        if not self.openai_key:
            return "Set OPENAI_API_KEY to enable voice."
        if self.pipeline == "b4" and not self.sarvam_key:
            return "Set SARVAM_API_KEY to enable B4."
        return None
