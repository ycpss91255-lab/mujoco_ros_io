FROM mcr.microsoft.com/playwright/python:v1.55.0-noble
RUN apt-get update -qq \
    && apt-get install -yq --no-install-recommends libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --break-system-packages playwright==1.55.0
