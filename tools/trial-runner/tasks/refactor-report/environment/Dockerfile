FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f

# Pi baked in at a pinned version so Harbor can skip installing it per trial.
RUN npm install -g --ignore-scripts @earendil-works/pi-coding-agent@1.8.0 && pi --version

# Harbor's pi adapter runs `. ~/.nvm/nvm.sh; pi ...`; give it a no-op file.
RUN mkdir -p /root/.nvm && printf '# stub: node is on PATH\n' > /root/.nvm/nvm.sh

RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# The module under refactor and its visible tests.
COPY app/ /app/
