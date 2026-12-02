FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PIP_BREAK_SYSTEM_PACKAGES=1
ENV FACEFUSION_DIR=/opt/facefusion
ENV DATA_DIR=/var/data

RUN apt-get update && apt-get install -y \
    python3.12 python3.12-venv python3-pip \
    git ffmpeg curl libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch 3.9.2 \
    https://github.com/facefusion/facefusion.git /opt/facefusion

WORKDIR /opt/facefusion

RUN python3.12 install.py default --skip-conda

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

RUN mkdir -p /var/data/uploads /var/data/outputs

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}"]
