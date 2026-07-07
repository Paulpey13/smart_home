FROM python:3.11-slim

# System libraries:
# - libportaudio2: microphone capture (sounddevice)
# - ALSA + SDL2 mixer + glib: audio playback (pygame)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libportaudio2 \
    libasound2 \
    alsa-utils \
    libsdl2-2.0-0 \
    libsdl2-mixer-2.0-0 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first so this layer is cached across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY assistant/ assistant/
COPY config/ config/
COPY scripts/ scripts/

# Persist conversation memory and the Vosk model outside the container.
VOLUME ["/app/data", "/app/models"]

CMD ["python", "main.py"]
