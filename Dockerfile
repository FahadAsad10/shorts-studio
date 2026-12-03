FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN useradd --create-home --uid 10001 app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY shorts_studio ./shorts_studio
COPY examples ./examples
USER app
ENV PYTHONPATH=/app
WORKDIR /work
# docker run --rm -v "$PWD:/work" shorts-studio make "your topic" -o short.mp4
ENTRYPOINT ["python", "-m", "shorts_studio"]
CMD ["--help"]
