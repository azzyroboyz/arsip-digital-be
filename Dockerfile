FROM python:3.12-slim
# Mencegah Python menulis file .pyc dan memaksa output log langsung tampil
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
WORKDIR /app
# Install dependensi terlebih dahulu untuk memanfaatkan layer caching Docker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Salin seluruh kode project ke dalam container
COPY . .
EXPOSE 8003
CMD ["python", "manage.py", "runserver", "0.0.0.0:8003"]
