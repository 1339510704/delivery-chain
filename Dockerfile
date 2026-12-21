FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV DELIVERY_HOST=0.0.0.0 DELIVERY_PORT=8765
EXPOSE 8765
CMD ["python","app/server.py"]
