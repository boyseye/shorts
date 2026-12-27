FROM node:24-bookworm-slim AS js
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends curl ffmpeg fonts-noto-cjk ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=js /usr/local/bin/node /usr/local/bin/node
RUN pip install --no-cache-dir "yt-dlp[default]==2026.12.12"
RUN useradd --create-home studio
WORKDIR /app
COPY studio.py studio.html ./
USER studio
ENV BIND_HOST=0.0.0.0 PYTHONUNBUFFERED=1
EXPOSE 8766
CMD ["python", "studio.py", "--port", "8766"]
