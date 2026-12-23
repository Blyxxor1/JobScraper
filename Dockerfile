FROM python:3.14-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py bot.py db.py job_service.py sources.py scraper.py dou.py robota.py linkedin.py ./
COPY database/connection.py database/connection.py

CMD ["python", "main.py"]
