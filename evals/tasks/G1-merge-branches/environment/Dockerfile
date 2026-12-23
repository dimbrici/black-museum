FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && pip install --no-cache-dir pytest
WORKDIR /app
COPY setup.sh /tmp/setup.sh
COPY repo/ /app/
RUN cd /app && bash /tmp/setup.sh
