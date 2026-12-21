FROM python:3.13-slim
WORKDIR /srv
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app /srv/app
# The map library is served by the app itself, pinned to one version.
ADD https://unpkg.com/maplibre-gl@5.6.0/dist/maplibre-gl.js /srv/app/static/vendor/maplibre-gl.js
ADD https://unpkg.com/maplibre-gl@5.6.0/dist/maplibre-gl.css /srv/app/static/vendor/maplibre-gl.css
RUN chmod -R a+rX /srv/app
USER nobody
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
