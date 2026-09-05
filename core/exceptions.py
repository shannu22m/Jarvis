"""
JARVIS — Custom Exception Hierarchy

All JARVIS errors inherit from JarvisError so callers can catch
the whole family or individual module errors specifically.
"""


class JarvisError(Exception):
    """Base exception for all JARVIS errors."""

    def __init__(self, message: str, module: str = "jarvis"):
        self.module = module
        super().__init__(f"[{module.upper()}] {message}")


class ModuleError(JarvisError):
    """Generic error raised by any JARVIS module."""
    pass


class ConfigError(JarvisError):
    """Invalid or missing configuration."""
    def __init__(self, message: str):
        super().__init__(message, module="config")


class AudioError(ModuleError):
    """Microphone or audio stream error."""
    def __init__(self, message: str):
        super().__init__(message, module="audio")


class WakeWordError(ModuleError):
    """Wake word model loading or inference error."""
    def __init__(self, message: str):
        super().__init__(message, module="wakeword")


class STTError(ModuleError):
    """Speech-to-text transcription error."""
    def __init__(self, message: str):
        super().__init__(message, module="stt")


class TTSError(ModuleError):
    """Text-to-speech synthesis or playback error."""
    def __init__(self, message: str):
        super().__init__(message, module="tts")


class ConversationError(ModuleError):
    """LLM conversation error."""
    def __init__(self, message: str):
        super().__init__(message, module="conversation")


class MemoryError(ModuleError):
    """Vector store or long-term memory error."""
    def __init__(self, message: str):
        super().__init__(message, module="memory")


class AgentError(ModuleError):
    """Multi-agent orchestration error."""
    def __init__(self, message: str):
        super().__init__(message, module="agent")


class AutomationError(ModuleError):
    """Desktop automation error."""
    def __init__(self, message: str):
        super().__init__(message, module="automation")


class DocumentError(ModuleError):
    """Document processing or OCR error."""
    def __init__(self, message: str):
        super().__init__(message, module="document")


class DatabaseError(JarvisError):
    """Database read/write error."""
    def __init__(self, message: str):
        super().__init__(message, module="database")


class IntegrationError(JarvisError):
    """Third-party API integration error."""
    def __init__(self, message: str, service: str = "external"):
        super().__init__(message, module=f"integration.{service}")
