FROM python:3.13-slim

WORKDIR /opt/clouddesk

COPY app ./app
COPY database ./database
COPY requirements.txt .

ENV CLOUDDESK_HOST=0.0.0.0
ENV CLOUDDESK_PORT=8080
ENV CLOUDDESK_DB=/opt/clouddesk/data/clouddesk.sqlite3

RUN mkdir -p /opt/clouddesk/data
RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8080

CMD ["python", "app/app.py"]
