FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home app && mkdir /data && chown app:app /data
COPY services services
COPY tests tests
COPY scripts scripts
USER app
CMD ["python", "-m", "services.main"]
