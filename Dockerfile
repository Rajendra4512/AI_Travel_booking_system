FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System dependencies for psycopg (libpq) and git-based installs
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first for better layer caching
COPY requirements.txt ./
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Install local aviationstack-mcp package (deps already satisfied by requirements.txt)
COPY aviationstack-mcp ./aviationstack-mcp
RUN pip install --no-cache-dir --no-deps --ignore-requires-python ./aviationstack-mcp

# Copy application source
COPY . .

# Ensure travel_plans output directory exists
RUN mkdir -p /app/travel_plans

EXPOSE 6042

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:6042/_stcore/health || exit 1

CMD ["streamlit", "run", "frontend.py", "--server.port=6042", "--server.address=0.0.0.0", "--server.headless=true"]
