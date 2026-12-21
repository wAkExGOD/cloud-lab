FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir boto3==1.40.76
COPY *.py ./
ENTRYPOINT ["python"]
