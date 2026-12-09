# Oahu Solar Lookup for Render (see deploy/README.md). The permit and building databases ship inside the image;
# the tracker database (saved properties, lists) lives on Render's persistent disk at /var/data.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN cat deploy/data/permits.db.gz.part-* | gunzip > data/permits.db \
 && gunzip -c deploy/data/buildings.db.gz > data/buildings.db \
 && rm -rf deploy/data
ENV OAHU_SOLAR_TRACKER_DB=/var/data/tracker.db
CMD streamlit run app.py --server.port ${PORT:-8501} --server.address 0.0.0.0 --server.headless true
