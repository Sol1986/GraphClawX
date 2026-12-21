FROM nvcr.io/nvidia/base/ubuntu:24.04

USER root

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        python3 \
        python3-venv \
        ca-certificates && \
    rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/acquisition-venv

COPY requirements.txt /tmp/requirements.txt

RUN /opt/acquisition-venv/bin/pip install \
    --no-cache-dir \
    -r /tmp/requirements.txt

ENV PATH="/opt/acquisition-venv/bin:${PATH}"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

USER ubuntu

WORKDIR /sandbox
