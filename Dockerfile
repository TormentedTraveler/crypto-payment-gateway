FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements-postgres.txt
COPY app ./app
RUN useradd -m pgs && mkdir /data && chown pgs /data
USER pgs
EXPOSE 8000
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
