"""Application settings.

All DSP tuning knobs live here so the pipeline can be tweaked without
touching service code. Values can be overridden via environment variables
or a .env file (e.g. WOODSHED_FRAME_SIZE=4096).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WOODSHED_", env_file=".env", extra="ignore"
    )

    # Analysis window: 2048 samples ~= 43 ms at 48 kHz.
    frame_size: int = 2048
    # 50% overlap for smooth note tracking.
    hop_size: int = 1024

    # YIN
    yin_threshold: float = 0.15
    fmin: float = 60.0    # below bari sax low Ab (~65 Hz)
    fmax: float = 2500.0  # above alto sax altissimo

    # Detections below this confidence are not sent to the client.
    min_confidence: float = 0.5
    # RMS noise gate — windows quieter than this are treated as silence.
    rms_gate: float = 0.01

    # Emit at most one note event per this interval unless the note changes.
    emit_interval_ms: int = 100

    default_instrument: str = "alto_sax"
    default_sample_rate: int = 48000


settings = Settings()
