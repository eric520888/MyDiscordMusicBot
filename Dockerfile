FROM python:3.11-slim AS base
ENV DENO_NO_UPDATE_CHECK=1 DENO_NO_PROMPT=1 \
    PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2
RUN apt-get update && apt-get install -y --no-install-recommends \
    libopus0 ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

FROM base AS provider-build
ARG DENO_VERSION=2.9.4
ARG BGUTIL_VERSION=2.0.2
ARG NODE_VERSION=22.23.2
ARG TARGETARCH

# Fetch and verify both runtimes; build-only tools stay in this stage.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    unzip \
    xz-utils \
    && case "${TARGETARCH:-$(uname -m)}" in \
        amd64|x86_64) deno_arch=x86_64 ;; \
        arm64|aarch64) deno_arch=aarch64 ;; \
        *) echo "Unsupported architecture: ${TARGETARCH:-$(uname -m)}" >&2; exit 1 ;; \
    esac \
    && deno_asset="deno-${deno_arch}-unknown-linux-gnu.zip" \
    && curl -fsSL \
        "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/${deno_asset}" \
        -o "/tmp/${deno_asset}" \
    && curl -fsSL \
        "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/${deno_asset}.sha256sum" \
        -o "/tmp/${deno_asset}.sha256sum" \
    && cd /tmp \
    && sha256sum -c "${deno_asset}.sha256sum" \
    && unzip -q "${deno_asset}" -d /usr/local/bin \
    && chmod 0755 /usr/local/bin/deno \
    && /usr/local/bin/deno --version \
    && rm -f "/tmp/${deno_asset}" "/tmp/${deno_asset}.sha256sum" \
    && rm -rf /var/lib/apt/lists/*

# Node handles both YouTube's EJS challenge and the PO-token provider.
# Deno remains available as a secondary runtime.
RUN case "${TARGETARCH:-$(uname -m)}" in \
        amd64|x86_64) node_arch=x64 ;; \
        arm64|aarch64) node_arch=arm64 ;; \
        *) echo "Unsupported architecture: ${TARGETARCH:-$(uname -m)}" >&2; exit 1 ;; \
    esac \
    && node_asset="node-v${NODE_VERSION}-linux-${node_arch}.tar.xz" \
    && curl -fsSL \
        "https://nodejs.org/download/release/v${NODE_VERSION}/${node_asset}" \
        -o "/tmp/${node_asset}" \
    && curl -fsSL \
        "https://nodejs.org/download/release/v${NODE_VERSION}/SHASUMS256.txt" \
        -o /tmp/node-SHASUMS256.txt \
    && cd /tmp \
    && grep " ${node_asset}$" node-SHASUMS256.txt | sha256sum -c - \
    && mkdir -p /usr/local/lib/nodejs \
    && tar -xJf "${node_asset}" \
        --strip-components=1 \
        -C /usr/local/lib/nodejs \
    && ln -s /usr/local/lib/nodejs/bin/node /usr/local/bin/node \
    && ln -s /usr/local/lib/nodejs/bin/npm /usr/local/bin/npm \
    && ln -s /usr/local/lib/nodejs/bin/npx /usr/local/bin/npx \
    && node --version \
    && rm -f "/tmp/${node_asset}" /tmp/node-SHASUMS256.txt

# Install the yt-dlp PO-token generator used for YouTube requests from
# datacenter IPs. The matching Python plugin is pinned in requirements.txt.
RUN mkdir -p /opt/bgutil-ytdlp-pot-provider \
    && curl -fsSL \
        "https://github.com/Brainicism/bgutil-ytdlp-pot-provider/archive/refs/tags/${BGUTIL_VERSION}.tar.gz" \
        -o /tmp/bgutil-ytdlp-pot-provider.tar.gz \
    && tar -xzf /tmp/bgutil-ytdlp-pot-provider.tar.gz \
        --strip-components=1 \
        -C /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && npm ci --no-audit --no-fund \
    && npx --no-install tsc \
    && npm prune --omit=dev --no-audit --no-fund \
    && node build/generate_once.js --version \
    && rm -f /tmp/bgutil-ytdlp-pot-provider.tar.gz

FROM base AS runtime
ARG BGUTIL_VERSION=2.0.2
COPY --from=provider-build /usr/local/bin/deno /usr/local/bin/deno
COPY --from=provider-build /usr/local/lib/nodejs/bin/node /usr/local/bin/node
# Keep the Deno TypeScript sources as well as the compiled Node generator.
COPY --from=provider-build /opt/bgutil-ytdlp-pot-provider/server /opt/bgutil-ytdlp-pot-provider/server
WORKDIR /app

# 複製「函式庫清單」
COPY requirements.txt .

# 【第二步：依 requirements 安裝 Python 函式庫】
# requirements 會一併安裝 Discord DAVE 與 yt-dlp 的 Deno/EJS 支援。
RUN pip install --no-cache-dir -r requirements.txt && pip check
RUN python -c "import importlib, yt_dlp, yt_dlp_ejs; plugin = importlib.import_module('yt_dlp_plugins.extractor.getpot_bgutil_script'); assert plugin.BgUtilScriptNodePTP.PROVIDER_VERSION == '${BGUTIL_VERSION}'; print(yt_dlp.version.__version__)" \
    && deno --version \
    && node /opt/bgutil-ytdlp-pot-provider/server/build/generate_once.js --version \
    && test -f /opt/bgutil-ytdlp-pot-provider/server/src/generate_once.ts \
    && ffmpeg -version > /dev/null

# 【第三步：複製所有程式碼】
COPY main.py .
COPY cogs/ cogs/
COPY sounds/ sounds/
COPY tools/check_startup.py tools/check_startup.py
RUN python tools/check_startup.py \
    && python -c "from davey import DaveSession; import nacl.secret; from google.protobuf.message_factory import GetMessageClass" \
    && ffmpeg -nostdin -v error -i sounds/night.mp3 -t 0.2 -vn -c:a libopus -f null -

# 【第四步：啟動指令】
CMD ["python", "main.py"]
