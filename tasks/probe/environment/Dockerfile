FROM ubuntu:24.04
RUN apt-get update && apt-get install -y python3 curl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY probe.py /app/probe.py
