# The official Whisper app image, so the libraries are exactly what the live app runs.
FROM ghcr.io/home-assistant/app-whisper:3.10.0
COPY bench.py /bench.py
HEALTHCHECK NONE
ENTRYPOINT []
CMD ["python3", "-u", "/bench.py"]
